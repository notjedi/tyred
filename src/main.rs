#![no_std]
#![no_main]

use bt_hci::param::{FilterDuplicates, LeExtAdvReportsIter};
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
use embassy_time::Timer;
use embassy_usb::Builder;
use embassy_usb::class::cdc_acm::{CdcAcmClass, State};
use embassy_usb::driver::EndpointError;
use heapless::{String, format};
use nrf_mpsl::{MultiprotocolServiceLayer, raw};
use nrf_sdc::SoftdeviceController;
use panic_halt as _;
use trouble_host::{Address, HostResources};
use trouble_host::connection::ScanConfig;
use trouble_host::prelude::{DefaultPacketPool, EventHandler};
use trouble_host::scan::Scanner;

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

struct Printer;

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
    log(format!(64; "required_mem: {required_mem}\r\n").unwrap().as_str()).await;
     */

    let sdc = build_sdc(sdc_peri, &mut rng, &mpsl, &mut sdc_mem).unwrap();
    log("sdc ok\r\n").await;

    let addr = Address::random([0xff, 0x8f, 0x1b, 0x05, 0xe4, 0xff]);
    let mut resources = HostResources::<DefaultPacketPool, CONNECTIONS_MAX, L2CAP_CHANNELS_MAX>::new();
    let stack = trouble_host::new(sdc, &mut resources).set_random_address(addr).build();
    let (mut central, mut runner) = (stack.central(), stack.runner());

    let scanner_fut = async {
        let scan_config = ScanConfig { filter_duplicates: FilterDuplicates::Enabled, ..Default::default() };
        let mut scanner = Scanner::new(&mut central);
        let _session = scanner.scan_ext(&scan_config).await.unwrap();
        loop {
            Timer::after_secs(10).await;
        }
    };

    log("starting\r\n").await;
    let usb_futs = join3(usb_fut, read_write_fut, vbus_detect_fut);
    let ble_futs = join3(mpsl.run(), runner.run_with_handler(&Printer), scanner_fut);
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
    // log(format!(64; "required_mem: {required_mem}\r\n").unwrap().as_str()).await;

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

impl EventHandler for Printer {
    fn on_ext_adv_reports(&self, reports: LeExtAdvReportsIter) {
        for report in reports.flatten() {
            let a = report.addr.raw();
            let msg_res = format!(
                64;
                "addr: {:02x}:{:02x}:{:02x}:{:02x}:{:02x}:{:02x}; rssi {}; addr_kind: {}\r\n",
                a[5], a[4], a[3], a[2], a[1], a[0], report.rssi, report.addr_kind.0
            );
            if let Ok(msg) = msg_res {
                let _ = LOG.try_send(msg);
            }
        }
    }
}
