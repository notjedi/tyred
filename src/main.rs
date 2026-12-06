#![no_std]
#![no_main]

mod ble;
mod decode;
mod gatt;
mod log;
mod scan;
mod usb;

use embassy_executor::Spawner;
use embassy_futures::join::join;
use embassy_nrf::config::{Config, HfclkSource};
use embassy_nrf::gpio::{Level, OutputDrive, Pull};
use embassy_nrf::gpiote::{
    InputChannel, InputChannelPolarity, OutputChannel, OutputChannelPolarity,
};
use embassy_nrf::interrupt::{self, InterruptExt, Priority};
use embassy_nrf::ppi::Ppi;
use embassy_nrf::rng::{self, Rng};
use embassy_nrf::{bind_interrupts, peripherals};
use heapless::format;
use nrf_mpsl::{MultiprotocolServiceLayer, raw};
use panic_halt as _;

use crate::ble::SDC_MEM_SIZE;
use crate::log::{LOG_SIZE, log};
use crate::scan::Target;

/// Name of the device we connect to and explore over GATT.
const TARGET_NAME: &str = "DJTPMS";

bind_interrupts!(struct Irqs {
    USBD => embassy_nrf::usb::InterruptHandler<peripherals::USBD>;
    EGU0_SWI0 => nrf_mpsl::LowPrioInterruptHandler;
    CLOCK_POWER => nrf_mpsl::ClockInterruptHandler;
    RADIO => nrf_mpsl::HighPrioInterruptHandler;
    TIMER0 => nrf_mpsl::HighPrioInterruptHandler;
    RTC0 => nrf_mpsl::HighPrioInterruptHandler;
    RNG => rng::InterruptHandler<peripherals::RNG>;
});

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

    let (sdc, sdc_required) = ble::build_sdc(sdc_peri, &mut rng, &mpsl, &mut sdc_mem).unwrap();
    log("sdc ok\r\n").await;
    if let Ok(msg) = format!(LOG_SIZE; "sdc mem: need {sdc_required}, have {SDC_MEM_SIZE}\r\n") {
        log(&msg).await;
    }

    log("starting\r\n").await;
    join(
        usb::run(nn.USBD),
        ble::run(&mpsl, sdc, Target::Name(TARGET_NAME)),
    )
    .await;
}
