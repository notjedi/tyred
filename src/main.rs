#![no_std]
#![no_main]

use bt_hci::param::{BdAddr, FilterDuplicates, LeExtAdvReport, LeExtAdvReportsIter};
use core::cell::RefCell;
use core::fmt::Write;
use embassy_executor::Spawner;
use embassy_futures::join::{join, join3};
use embassy_futures::select::{Either, select};
use embassy_nrf::config::{Config, HfclkSource};
use embassy_nrf::gpio::{Level, OutputDrive, Pull};
use embassy_nrf::gpiote::{
    InputChannel, InputChannelPolarity, OutputChannel, OutputChannelPolarity,
};
use embassy_nrf::interrupt::{self, InterruptExt, Priority};
use embassy_nrf::mode::Async;
use embassy_nrf::ppi::Ppi;
use embassy_nrf::rng::{self, Rng};
use embassy_nrf::usb::vbus_detect::{SoftwareVbusDetect, VbusDetect};
use embassy_nrf::usb::{self, Driver};
use embassy_nrf::{bind_interrupts, pac, peripherals};
use embassy_sync::blocking_mutex::raw::ThreadModeRawMutex;
use embassy_sync::channel::Channel;
use embassy_time::{Instant, Timer};
use embassy_usb::Builder;
use embassy_usb::class::cdc_acm::{CdcAcmClass, State};
use embassy_usb::driver::EndpointError;
use heapless::index_map::FnvIndexMap;
use heapless::{String, format};
use nrf_mpsl::{MultiprotocolServiceLayer, raw};
use nrf_sdc::SoftdeviceController;
use panic_halt as _;
use trouble_host::connection::ScanConfig;
use trouble_host::prelude::{DefaultPacketPool, EventHandler};
use trouble_host::scan::Scanner;
use trouble_host::{Address, HostResources};
use trouble_host::advertise::AdStructure;

bind_interrupts!(struct Irqs {
    USBD => usb::InterruptHandler<peripherals::USBD>;
    EGU0_SWI0 => nrf_mpsl::LowPrioInterruptHandler;
    CLOCK_POWER => nrf_mpsl::ClockInterruptHandler;
    RADIO => nrf_mpsl::HighPrioInterruptHandler;
    TIMER0 => nrf_mpsl::HighPrioInterruptHandler;
    RTC0 => nrf_mpsl::HighPrioInterruptHandler;
    RNG => rng::InterruptHandler<peripherals::RNG>;
});

const LOG_SIZE: usize = 64;
static LOG: Channel<ThreadModeRawMutex, String<LOG_SIZE>, 32> = Channel::new();

/// Bytes the SDC needs for the features turned on in `build_sdc`.
/// Get it from `Builder::required_memory()` whenever those features change.
// const SDC_MEM_SIZE: usize = 1520; // for legacy
// const SDC_MEM_SIZE: usize = 2784; // w peripheral and adv count
const SDC_MEM_SIZE: usize = 2368;

const CONNECTIONS_MAX: usize = 1;
const L2CAP_CHANNELS_MAX: usize = 2;

/// How many devices we remember. Must be a power of two (heapless index map).
const DEVICES_MAX: usize = 16;
/// Longest name we keep, in bytes: the Bluetooth spec's max device name length.
const NAME_SIZE: usize = 248;
/// Room for one full device line before it's split into LOG_SIZE chunks:
/// address (17) + rssi (5) + " C" (2) + company (5) + space (1) + name + "\r\n" (2).
const LINE_SIZE: usize = 32 + NAME_SIZE;

/// Everything we know about one advertiser, merged from all the reports it sends.
#[derive(Debug)]
struct Device {
    /// Signal strength of the latest report, in dBm (closer to 0 = nearer).
    rssi: i8,
    /// Transmit power the device says it uses, if it told us.
    tx_power: Option<i8>,
    /// Whether it accepts connections (needed later for GATT reads).
    connectable: bool,
    /// Local name from its advert or scan response, if it sends one.
    name: Option<String<NAME_SIZE>>,
    /// Whether `name` is the complete name (0x09) rather than a shortened one (0x08).
    name_complete: bool,
    /// Bluetooth SIG company id from manufacturer data (0x004c = Apple).
    company: Option<u16>,
    /// How many reports we've had from this address.
    reports: u32,
    /// When we last heard from it; used to evict the stalest device when full.
    last_seen: Instant,
}

/// Scan event handler: keeps a table of devices keyed by address.
struct Printer {
    devices: RefCell<FnvIndexMap<BdAddr, Device, DEVICES_MAX>>,
}

/*

1. https://github.com/embassy-rs/embassy/blob/main/examples/nrf52840/src/bin/pubsub.rs
2. https://github.com/embassy-rs/embassy/blob/main/examples/nrf52840/src/bin/usb_serial_multitask.rs
3. https://github.com/embassy-rs/embassy/blob/main/examples/nrf52840/src/bin/raw_spawn.rs

*/

#[embassy_executor::main]
async fn main(_spawner: Spawner) {
    /*
    we can also do the following:
      use embassy_nrf::pac;

      pac::CLOCK.tasks_hfclkstart().write_value(1);
      while pac::CLOCK.events_hfclkstarted().read() != 1 {}
       */
    let nn = {
        let mut config = Config::default();
        config.hfclk_source = HfclkSource::ExternalXtal;
        config.time_interrupt_priority = Priority::P2;
        config.gpiote_interrupt_priority = Priority::P2;
        embassy_nrf::init(config)
    };
    interrupt::USBD.set_priority(Priority::P2);

    // ---- USB CDC ACM ----
    let software_vbus_detect = SoftwareVbusDetect::new(false, false);
    let driver = Driver::new(nn.USBD, Irqs, &software_vbus_detect);

    let usb_config = {
        let mut c = embassy_usb::Config::new(0xc0de, 0xcafe);
        c.manufacturer = Some("Indiska");
        c.product = Some("Getting started w Embassy");
        c.serial_number = Some("tyred");
        c.max_power = 100;
        c.max_packet_size_0 = 64;
        c
    };

    let mut config_descriptor_buf = [0; 256];
    let mut bos_descriptor_buf = [0; 256];
    let mut msos_descriptor_buf = [0; 256];
    let mut control_buf = [0; 256];

    let max_packet_size = LOG_SIZE as u16;
    let mut state = State::new();
    let mut builder = Builder::new(
        driver,
        usb_config,
        &mut config_descriptor_buf,
        &mut bos_descriptor_buf,
        &mut msos_descriptor_buf,
        &mut control_buf,
    );
    let mut cdc_acm = CdcAcmClass::new(&mut builder, &mut state, max_packet_size);

    let mut usb = builder.build();
    let usb_fut = usb.run();

    let read_write_fut = async {
        loop {
            cdc_acm.wait_connection().await;
            while !cdc_acm.dtr() {
                Timer::after_millis(10).await;
            }
            Timer::after_millis(200).await;
            let _ = read_write(&mut cdc_acm).await;
        }
    };

    let vbus_detect_fut = async {
        let mut plugged = false;
        let mut ready = false;

        loop {
            let s = pac::POWER.usbregstatus().read();
            if s.vbusdetect() != plugged {
                plugged = s.vbusdetect();
                ready = false;
                software_vbus_detect.detected(plugged);
            }

            if plugged && !ready && s.outputrdy() {
                ready = true;
                software_vbus_detect.ready();
            }

            Timer::after_millis(100).await;
        }
    };

    // ---- Button toggles LED via PPI (no CPU) ----
    let led_chan = OutputChannel::new(
        nn.GPIOTE_CH0,
        nn.P0_15,
        Level::Low,
        OutputDrive::Standard,
        OutputChannelPolarity::Toggle,
    );
    let btn_chan = InputChannel::new(
        nn.GPIOTE_CH1,
        nn.P0_31,
        Pull::Up,
        InputChannelPolarity::HiToLo,
    );
    let mut btn_ppi = Ppi::new_one_to_one(nn.PPI_CH1, btn_chan.event_in(), led_chan.task_out());
    btn_ppi.enable();

    // ---- MPSL ----
    let mpsl = {
        let peri = nrf_mpsl::Peripherals::new(
            nn.RTC0,
            nn.TIMER0,
            nn.TEMP,
            nn.PPI_CH19,
            nn.PPI_CH30,
            nn.PPI_CH31,
        );
        let lfclk_cfg = raw::mpsl_clock_lfclk_cfg_t {
            source: raw::MPSL_CLOCK_LF_SRC_RC as u8,
            rc_ctiv: 32,
            rc_temp_ctiv: 1,
            accuracy_ppm: raw::MPSL_DEFAULT_CLOCK_ACCURACY_PPM as u16,
            skip_wait_lfclk_started: true,
        };
        MultiprotocolServiceLayer::new(peri, Irqs, lfclk_cfg).unwrap()
    };
    // Keep the crystal on for USB while MPSL manages the clocks.
    let _hfclk = mpsl.request_hfclk().await.unwrap();

    // ---- SoftDevice Controller ----
    // `sdc` borrows these two, so they must be declared before it and live as long.
    let mut rng = Rng::new(nn.RNG, Irqs);
    let mut sdc_mem = nrf_sdc::Mem::<SDC_MEM_SIZE>::new();

    let sdc_peri = nrf_sdc::Peripherals::new(
        nn.PPI_CH17,
        nn.PPI_CH18,
        nn.PPI_CH20,
        nn.PPI_CH21,
        nn.PPI_CH22,
        nn.PPI_CH23,
        nn.PPI_CH24,
        nn.PPI_CH25,
        nn.PPI_CH26,
        nn.PPI_CH27,
        nn.PPI_CH28,
        nn.PPI_CH29,
    );

    /*
    let builder = nrf_sdc::Builder::new().unwrap()
        .support_central()
        .support_scan()
        .support_ext_scan()
        .central_count(1).unwrap()
        .peripheral_count(0).unwrap()
        .adv_count(0).unwrap();

    let required_mem = builder.required_memory().unwrap();
    log(format!(LOG_ZSSIZE; "required_mem: {required_mem}\r\n").unwrap().as_str()).await;
     */

    let sdc = build_sdc(sdc_peri, &mut rng, &mpsl, &mut sdc_mem).unwrap();
    log("sdc ok\r\n").await;

    let addr = Address::random([0xff, 0x8f, 0x1b, 0x05, 0xe4, 0xff]);
    let mut resources =
        HostResources::<DefaultPacketPool, CONNECTIONS_MAX, L2CAP_CHANNELS_MAX>::new();
    let stack = trouble_host::new(sdc, &mut resources)
        .set_random_address(addr)
        .build();
    let (mut central, mut runner) = (stack.central(), stack.runner());

    // Our own address, printed the usual way (bytes are stored little-endian, so reversed).
    // Others see it in our scan requests, since active scanning asks devices for more data.
    let a = addr.addr.raw();
    if let Ok(msg) = format!(
        LOG_SIZE;
        "our addr: {:02x}:{:02x}:{:02x}:{:02x}:{:02x}:{:02x}\r\n",
        a[5], a[4], a[3], a[2], a[1], a[0]
    ) {
        log(&msg).await;
    }

    let scanner_fut = async {
        let scan_config = ScanConfig {
            // Our device table dedupes now. The controller's filter would also drop
            // repeat scan responses, so names are lost once a device is evicted.
            filter_duplicates: FilterDuplicates::Disabled,
            ..Default::default()
        };
        let mut scanner = Scanner::new(&mut central);
        let _session = scanner.scan_ext(&scan_config).await.unwrap();
        loop {
            Timer::after_secs(10).await;
        }
    };

    let printer = Printer {
        devices: RefCell::new(FnvIndexMap::new()),
    };
    log("starting\r\n").await;
    let usb_futs = join3(usb_fut, read_write_fut, vbus_detect_fut);
    let ble_futs = join3(mpsl.run(), runner.run_with_handler(&printer), scanner_fut);
    join(usb_futs, ble_futs).await;
}

/// Configure the SoftDevice Controller for scanning + one central connection.
fn build_sdc<'d, const N: usize>(
    p: nrf_sdc::Peripherals<'d>,
    rng: &'d mut Rng<'static, Async>,
    mpsl: &'d MultiprotocolServiceLayer<'_>,
    mem: &'d mut nrf_sdc::Mem<N>,
) -> Result<SoftdeviceController<'d>, nrf_sdc::Error> {
    // Initialize the SoftDevice Controller
    let builder = nrf_sdc::Builder::new()?
        .support_central()
        .support_scan()
        .support_ext_scan()
        .central_count(1)?
        .peripheral_count(0)?
        .adv_count(0)?;

    // let required_mem = builder.required_memory().unwrap();
    // log(format!(LOG_SIZE; "required_mem: {required_mem}\r\n").unwrap().as_str()).await;

    builder.build(p, rng, mpsl, mem)
}

async fn log(msg: &str) {
    if let Ok(s) = String::try_from(msg) {
        LOG.send(s).await;
    }
}

async fn read_write<'d, V: VbusDetect + 'd>(
    cdc_acm: &mut CdcAcmClass<'d, Driver<'d, V>>,
) -> Result<(), EndpointError> {
    let mut buf = [0u8; LOG_SIZE];
    loop {
        match select(cdc_acm.read_packet(&mut buf), LOG.receive()).await {
            Either::First(res) => {
                let size = res?;
                let data = &mut buf[..size];
                data.make_ascii_lowercase();
                cdc_acm.write_packet(data).await?;
            }
            Either::Second(msg) => {
                cdc_acm.write_packet(msg.as_bytes()).await?;
                if msg.len() == LOG_SIZE {
                    cdc_acm.write_packet(&[]).await?;
                }
            }
        };
    }
}

impl Device {
    fn new() -> Self {
        Self {
            rssi: 0,
            tx_power: None,
            connectable: false,
            name: None,
            name_complete: false,
            company: None,
            reports: 0,
            last_seen: Instant::now(),
        }
    }

    /// Merge one report into what we know.
    /// Returns true when we learned something worth printing (a new name or company).
    fn update(&mut self, report: &LeExtAdvReport) -> bool {
        self.rssi = report.rssi;
        self.reports += 1;
        self.last_seen = Instant::now();
        // `|=`: a scan response may not repeat the connectable bit, so never clear it.
        self.connectable |= report.event_kind.connectable();
        // 127 means "not available" in the HCI report.
        if report.tx_power != 127 {
            self.tx_power = Some(report.tx_power);
        }

        let mut learned = false;
        for ad in AdStructure::decode(report.data).flatten() {
            match ad {
                AdStructure::CompleteLocalName(n) => learned |= self.set_name(n, true),
                // Never let a shortened name replace a complete one: many devices send
                // the short one in the advert and the full one in the scan response.
                AdStructure::ShortenedLocalName(n) if !self.name_complete => {
                    learned |= self.set_name(n, false)
                }
                // Keep only the first company id: devices with several adverts (TVs, PCs)
                // send different ids, and the payload itself changes every few seconds.
                AdStructure::ManufacturerSpecificData { company_identifier, .. } => {
                    if self.company.is_none() {
                        self.company = Some(company_identifier);
                        learned = true;
                    }
                }
                AdStructure::TxPowerLevel(p) => self.tx_power = Some(p),
                _ => {}
            }
        }
        learned
    }

    /// Store a name. Returns true if it changed.
    fn set_name(&mut self, bytes: &[u8], complete: bool) -> bool {
        let name = utf8_prefix(bytes, NAME_SIZE);
        if self.name.as_deref() == Some(name) {
            return false;
        }
        self.name = String::try_from(name).ok();
        self.name_complete = complete;
        true
    }
}

impl EventHandler for Printer {
    fn on_ext_adv_reports(&self, reports: LeExtAdvReportsIter) {
        let mut devices = self.devices.borrow_mut();
        for report in reports.flatten() {
            let is_new = !devices.contains_key(&report.addr);
            if is_new {
                if devices.len() == DEVICES_MAX {
                    // Table full: drop the device we heard from longest ago.
                    // Phones change their address every ~15 min, so old entries go stale.
                    let oldest = devices
                        .iter()
                        .min_by_key(|(_, d)| d.last_seen)
                        .map(|(addr, _)| *addr);
                    if let Some(addr) = oldest {
                        devices.remove(&addr);
                    }
                }
                if devices.insert(report.addr, Device::new()).is_err() {
                    continue;
                }
            }

            if let Some(dev) = devices.get_mut(&report.addr) {
                let learned = dev.update(&report);
                if is_new || learned {
                    log_device(&report.addr, dev);
                }
            }
        }
    }
}

/// Same as `log_device`, but prints every field via `#[derive(Debug)]`:
/// "aa:bb:cc:dd:ee:ff Device { rssi: -60, tx_power: None, ... }".
/// Debug output is wordier (and escapes the name), so it gets a bigger buffer.
#[allow(dead_code)] // kept for debugging; swap it in where log_device is called
fn log_device_debug(addr: &BdAddr, dev: &Device) {
    let a = addr.raw();
    if let Ok(msg) = format!(
        512;
        "{:02x}:{:02x}:{:02x}:{:02x}:{:02x}:{:02x} {:?}\r\n",
        a[5], a[4], a[3], a[2], a[1], a[0], dev
    ) {
        log_chunked(&msg);
    }
}

/// One line per device: "aa:bb:cc:dd:ee:ff -60 C 004c name". C = connectable.
/// Lines longer than LOG_SIZE (long names) go out in several chunks.
fn log_device(addr: &BdAddr, dev: &Device) {
    let a = addr.raw();
    let Ok(mut msg) = format!(
        LINE_SIZE;
        "{:02x}:{:02x}:{:02x}:{:02x}:{:02x}:{:02x} {}",
        a[5], a[4], a[3], a[2], a[1], a[0], dev.rssi
    ) else {
        return;
    };
    if dev.connectable {
        let _ = msg.push_str(" C");
    }
    if let Some(c) = dev.company {
        let _ = write!(msg, " {c:04x}");
    }
    if let Some(name) = &dev.name {
        let _ = write!(msg, " {name}");
    }
    let _ = msg.push_str("\r\n");
    log_chunked(&msg);
}

/// Send text of any length through LOG in LOG_SIZE pieces.
/// Cuts only on char boundaries, so a multi-byte char is never split across two pieces.
fn log_chunked(s: &str) {
    let mut rest = s;
    while !rest.is_empty() {
        let mut end = rest.len().min(LOG_SIZE);
        while !rest.is_char_boundary(end) {
            end -= 1;
        }
        let (head, tail) = rest.split_at(end);
        if let Ok(chunk) = String::try_from(head) {
            let _ = LOG.try_send(chunk);
        }
        rest = tail;
    }
}

/// First `max` bytes of `bytes` as text, without cutting a multi-byte char in half.
fn utf8_prefix(bytes: &[u8], max: usize) -> &str {
    let b = &bytes[..bytes.len().min(max)];
    match core::str::from_utf8(b) {
        Ok(s) => s,
        // Keep only the valid part (a cut emoji, or a device sending junk).
        Err(e) => core::str::from_utf8(&b[..e.valid_up_to()]).unwrap_or(""),
    }
}
