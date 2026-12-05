#![no_std]
#![no_main]

use bt_hci::param::{BdAddr, FilterDuplicates, LeExtAdvReport, LeExtAdvReportsIter};
use bt_hci::uuid::{BluetoothUuid16, characteristic, service};
use core::cell::{Cell, RefCell};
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
use embassy_sync::signal::Signal;
use embassy_time::{Duration, Instant, Timer, with_timeout};
use embassy_usb::Builder;
use embassy_usb::class::cdc_acm::{CdcAcmClass, State};
use embassy_usb::driver::EndpointError;
use heapless::index_map::FnvIndexMap;
use heapless::{String, format};
use nrf_mpsl::{MultiprotocolServiceLayer, raw};
use nrf_sdc::SoftdeviceController;
use panic_halt as _;
use trouble_host::connection::{ConnectConfig, ScanConfig};
use trouble_host::prelude::{
    CharacteristicProp, CharacteristicProps, DefaultPacketPool, EventHandler, GattClient, Uuid,
};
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
// const SDC_MEM_SIZE: usize = 2368; // central + scan + ext scan (invalid combo per sdc.h)
// Generous until measured: build_sdc logs the real requirement at boot ("sdc mem").
const SDC_MEM_SIZE: usize = 4096;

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

/// Name of the device we connect to and explore over GATT.
const TARGET_NAME: &str = "LE_WF-1000XM5";
/// How many GATT services / characteristics per service we have room for.
const SERVICES_MAX: usize = 16;
const CHARS_MAX: usize = 16;
/// Room for one decoded value line: "    = " + a quoted 248-byte name + "\r\n".
const VALUE_LINE_SIZE: usize = 16 + NAME_SIZE;

/// The scan handler (sync) hands the target's address to the BLE future (async) through this.
static TARGET: Signal<ThreadModeRawMutex, Address> = Signal::new();

/// Scan event handler: keeps a table of devices keyed by address.
struct Printer {
    devices: RefCell<FnvIndexMap<BdAddr, Device, DEVICES_MAX>>,
    /// Set once TARGET has been signalled, so we only pick the target once.
    target_found: Cell<bool>,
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

    let (sdc, sdc_required) = build_sdc(sdc_peri, &mut rng, &mpsl, &mut sdc_mem).unwrap();
    log("sdc ok\r\n").await;
    if let Ok(msg) = format!(LOG_SIZE; "sdc mem: need {sdc_required}, have {SDC_MEM_SIZE}\r\n") {
        log(&msg).await;
    }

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

    // Scan until TARGET_NAME shows up, connect to it, list its GATT services and
    // characteristics, then disconnect. The other futures keep running afterwards.
    let ble_fut = async {
        // 1. Scan until the handler signals the target's address.
        let target = {
            let scan_config = ScanConfig {
                // Our device table dedupes now. The controller's filter would also drop
                // repeat scan responses, so names are lost once a device is evicted.
                filter_duplicates: FilterDuplicates::Disabled,
                ..Default::default()
            };
            let mut scanner = Scanner::new(&mut central);
            let Ok(session) = scanner.scan_ext(&scan_config).await else {
                log("scan failed\r\n").await;
                return;
            };
            let target = TARGET.wait().await;
            // Dropping the session only *requests* a stop; the runner disables
            // scanning later. `stop()` waits until the controller has really
            // stopped, otherwise connecting gets "Command Disallowed".
            session.stop().await;
            target
        };

        // 2. Connect to exactly that address.
        log("target found, connecting\r\n").await;
        let accept_list = [target];
        let config = ConnectConfig {
            scan_config: ScanConfig {
                filter_accept_list: &accept_list,
                ..Default::default()
            },
            connect_params: Default::default(),
        };
        // Extended scanning was used, so connect with the extended command too
        // (the BT spec rejects mixing legacy and extended commands).
        let conn = match with_timeout(Duration::from_secs(10), central.connect_ext(&config)).await
        {
            Ok(Ok(conn)) => conn,
            Ok(Err(e)) => {
                if let Ok(msg) = format!(128; "connect failed: {e:?}\r\n") {
                    log(&msg).await;
                }
                return;
            }
            Err(_) => {
                log("connect timed out\r\n").await;
                return;
            }
        };
        log("connected\r\n").await;

        // 3. GATT discovery. `client.task()` must run alongside: it receives the
        //    responses that `services()` / `characteristics()` are waiting for.
        let client = match GattClient::<_, DefaultPacketPool, SERVICES_MAX>::new(&stack, &conn).await
        {
            Ok(client) => client,
            Err(e) => {
                if let Ok(msg) = format!(128; "gatt client failed: {e:?}\r\n") {
                    log(&msg).await;
                }
                return;
            }
        };

        let discover = async {
            let services = match client.services().await {
                Ok(services) => services,
                Err(e) => {
                    if let Ok(msg) = format!(128; "services failed: {e:?}\r\n") {
                        log(&msg).await;
                    }
                    return;
                }
            };
            if let Ok(msg) = format!(LOG_SIZE; "{} services\r\n", services.len()) {
                log(&msg).await;
            }

            for service in &services {
                let mut line: String<128> = String::new();
                let _ = line.push_str("svc ");
                write_uuid(&mut line, &service.uuid());
                let range = service.handle_range();
                let _ = write!(line, " handles {}..={}\r\n", range.start(), range.end());
                log(&line).await;

                match client.characteristics::<CHARS_MAX>(service).await {
                    Ok(chars) => {
                        for c in &chars {
                            let mut line: String<128> = String::new();
                            let _ = line.push_str("  chr ");
                            write_uuid(&mut line, &c.uuid);
                            let _ = write!(line, " handle {} ", c.handle);
                            write_props(&mut line, c.props);
                            let _ = line.push_str("\r\n");
                            log(&line).await;

                            // Read and decode the standard (16-bit SIG) ones we can read.
                            // Vendor 128-bit ones are skipped: their format is private.
                            let Uuid::Uuid16(_) = c.uuid else { continue };
                            if !c.props.any(&[CharacteristicProp::Read]) {
                                continue;
                            }
                            let mut buf = [0u8; NAME_SIZE];
                            let mut line: String<VALUE_LINE_SIZE> = String::new();
                            let _ = line.push_str("    = ");
                            match client.read_characteristic(c, &mut buf).await {
                                Ok(n) => write_value(&mut line, c.uuid.as_short(), &buf[..n]),
                                Err(e) => {
                                    let _ = write!(line, "read failed: {e:?}");
                                }
                            }
                            let _ = line.push_str("\r\n");
                            log(&line).await;
                        }
                    }
                    Err(e) => {
                        if let Ok(msg) = format!(128; "  chars failed: {e:?}\r\n") {
                            log(&msg).await;
                        }
                    }
                }
            }
        };
        // Whichever finishes first ends the select: normally `discover`.
        select(client.task(), discover).await;

        log("done, disconnecting\r\n").await;
        conn.disconnect();
    };

    let printer = Printer {
        devices: RefCell::new(FnvIndexMap::new()),
        target_found: Cell::new(false),
    };
    log("starting\r\n").await;
    let usb_futs = join3(usb_fut, read_write_fut, vbus_detect_fut);
    let ble_futs = join3(mpsl.run(), runner.run_with_handler(&printer), ble_fut);
    join(usb_futs, ble_futs).await;
}

/// Configure the SoftDevice Controller for extended scanning + one central connection.
/// Also returns how many bytes of `mem` it needs, so SDC_MEM_SIZE can be tuned.
fn build_sdc<'d, const N: usize>(
    p: nrf_sdc::Peripherals<'d>,
    rng: &'d mut Rng<'static, Async>,
    mpsl: &'d MultiprotocolServiceLayer<'_>,
    mem: &'d mut nrf_sdc::Mem<N>,
) -> Result<(SoftdeviceController<'d>, usize), nrf_sdc::Error> {
    // Initialize the SoftDevice Controller.
    // sdc.h: support_ext_central covers extended scanner + initiator + central, and
    // "shall not be called together with" support_scan / support_ext_scan.
    let builder = nrf_sdc::Builder::new()?
        // .support_central()
        // .support_scan()
        // .support_ext_scan()
        .support_ext_central()
        .central_count(1)?
        .peripheral_count(0)?
        .adv_count(0)?;

    let required_mem = builder.required_memory()?;
    // log(format!(LOG_SIZE; "required_mem: {required_mem}\r\n").unwrap().as_str()).await;

    Ok((builder.build(p, rng, mpsl, mem)?, required_mem))
}

/// Queue text of any length for USB, in LOG_SIZE pieces.
/// Waits when the queue is full, so nothing is dropped (unlike `log_chunked`).
async fn log(msg: &str) {
    let mut rest = msg;
    while !rest.is_empty() {
        let (head, tail) = split_chunk(rest);
        if let Ok(s) = String::try_from(head) {
            LOG.send(s).await;
        }
        rest = tail;
    }
}

/// Split off the first LOG_SIZE bytes of `s`, without cutting a multi-byte char in half.
fn split_chunk(s: &str) -> (&str, &str) {
    let mut end = s.len().min(LOG_SIZE);
    while !s.is_char_boundary(end) {
        end -= 1;
    }
    s.split_at(end)
}

/// 16/32-bit UUIDs as "0x180f (Battery)"; 128-bit ones in the usual 8-4-4-4-12 form.
fn write_uuid<const N: usize>(out: &mut String<N>, uuid: &Uuid) {
    match uuid {
        Uuid::Uuid16(_) => {
            let id = uuid.as_short();
            let _ = write!(out, "0x{id:04x}");
            if let Some(name) = uuid16_name(id) {
                let _ = write!(out, " ({name})");
            }
        }
        Uuid::Uuid32(b) => {
            let _ = write!(out, "0x{:08x}", u32::from_le_bytes(*b));
        }
        Uuid::Uuid128(b) => {
            // Stored little-endian, so print the bytes back to front.
            for (i, byte) in b.iter().rev().enumerate() {
                if matches!(i, 4 | 6 | 8 | 10) {
                    let _ = out.push('-');
                }
                let _ = write!(out, "{byte:02x}");
            }
        }
    }
}

/// Company-owned ("member") 16-bit UUIDs. btuuid only has the SIG-defined lists.
const AMAZON_ALEXA: BluetoothUuid16 = BluetoothUuid16::new(0xfe03);
const GOOGLE_FAST_PAIR: BluetoothUuid16 = BluetoothUuid16::new(0xfe2c);

/// Names for the 16-bit UUIDs we've met. btuuid has the constants but no
/// number-to-name lookup. `BluetoothUuid16` derives `PartialEq + Eq`, so its
/// constants can be used directly as match patterns.
fn uuid16_name(id: u16) -> Option<&'static str> {
    Some(match BluetoothUuid16::new(id) {
        // Services
        service::GAP => "Generic Access",
        service::GATT => "Generic Attribute",
        service::DEVICE_INFORMATION => "Device Information",
        service::BATTERY => "Battery",
        AMAZON_ALEXA => "Amazon Alexa",
        GOOGLE_FAST_PAIR => "Google Fast Pair",
        // Characteristics
        characteristic::DEVICE_NAME => "Device Name",
        characteristic::APPEARANCE => "Appearance",
        characteristic::PERIPHERAL_PREFERRED_CONNECTION_PARAMETERS => "Preferred Conn Params",
        characteristic::SERVICE_CHANGED => "Service Changed",
        characteristic::BATTERY_LEVEL => "Battery Level",
        characteristic::MODEL_NUMBER_STRING => "Model Number",
        characteristic::SERIAL_NUMBER_STRING => "Serial Number",
        characteristic::FIRMWARE_REVISION_STRING => "Firmware Revision",
        characteristic::HARDWARE_REVISION_STRING => "Hardware Revision",
        characteristic::SOFTWARE_REVISION_STRING => "Software Revision",
        characteristic::MANUFACTURER_NAME_STRING => "Manufacturer Name",
        characteristic::PNP_ID => "PnP ID",
        characteristic::CENTRAL_ADDRESS_RESOLUTION => "Central Address Resolution",
        characteristic::CLIENT_SUPPORTED_FEATURES => "Client Supported Features",
        characteristic::DATABASE_HASH => "Database Hash",
        characteristic::SERVER_SUPPORTED_FEATURES => "Server Supported Features",
        _ => return None,
    })
}

/// Decode a standard characteristic's value; anything else is shown as hex.
fn write_value<const N: usize>(out: &mut String<N>, id: u16, v: &[u8]) {
    use characteristic::*;
    match BluetoothUuid16::new(id) {
        // Plain text: device name, model/serial/firmware/hardware/software, manufacturer.
        // Some devices pad with NULs, so trim those.
        DEVICE_NAME
        | MODEL_NUMBER_STRING
        | SERIAL_NUMBER_STRING
        | FIRMWARE_REVISION_STRING
        | HARDWARE_REVISION_STRING
        | SOFTWARE_REVISION_STRING
        | MANUFACTURER_NAME_STRING => {
            let text = utf8_prefix(v, v.len()).trim_end_matches('\0');
            let _ = write!(out, "\"{text}\"");
        }
        // Appearance: u16, top 10 bits = category, low 6 bits = subcategory.
        APPEARANCE if v.len() >= 2 => {
            let a = u16::from_le_bytes([v[0], v[1]]);
            let _ = write!(out, "0x{a:04x} (category {}, sub {})", a >> 6, a & 0x3f);
        }
        // Battery level in percent.
        BATTERY_LEVEL if !v.is_empty() => {
            let _ = write!(out, "{}%", v[0]);
        }
        // Preferred connection params: intervals in 1.25 ms, timeout in 10 ms units.
        PERIPHERAL_PREFERRED_CONNECTION_PARAMETERS if v.len() >= 8 => {
            let u = |i: usize| u16::from_le_bytes([v[i], v[i + 1]]) as u32;
            let _ = write!(
                out,
                "interval {}-{} us, latency {}, timeout {} ms",
                u(0) * 1250,
                u(2) * 1250,
                u(4),
                u(6) * 10
            );
        }
        // PnP ID: vendor id source (1 = Bluetooth SIG, 2 = USB), vendor, product, version.
        PNP_ID if v.len() >= 7 => {
            let u = |i: usize| u16::from_le_bytes([v[i], v[i + 1]]);
            let _ = write!(
                out,
                "src {} vendor 0x{:04x} product 0x{:04x} version 0x{:04x}",
                v[0],
                u(1),
                u(3),
                u(5)
            );
        }
        _ => {
            // Cap the dump so the line (and its "\r\n") always fits.
            let _ = write!(out, "{} bytes:", v.len());
            for b in v.iter().take(32) {
                let _ = write!(out, " {b:02x}");
            }
            if v.len() > 32 {
                let _ = out.push_str(" ...");
            }
        }
    }
}

/// Characteristic properties as short flags:
/// R = read, W = write, w = write without response, N = notify, I = indicate.
fn write_props<const N: usize>(out: &mut String<N>, props: CharacteristicProps) {
    let flags = [
        (CharacteristicProp::Read, 'R'),
        (CharacteristicProp::Write, 'W'),
        (CharacteristicProp::WriteWithoutResponse, 'w'),
        (CharacteristicProp::Notify, 'N'),
        (CharacteristicProp::Indicate, 'I'),
    ];
    for (prop, flag) in flags {
        if props.any(&[prop]) {
            let _ = out.push(flag);
        }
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

                // Pick the target once: right name and it accepts connections.
                if !self.target_found.get()
                    && dev.connectable
                    && dev.name.as_deref() == Some(TARGET_NAME)
                {
                    self.target_found.set(true);
                    TARGET.signal(Address {
                        kind: report.addr_kind,
                        addr: report.addr,
                    });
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
        let (head, tail) = split_chunk(rest);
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
