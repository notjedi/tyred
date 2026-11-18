#![no_std]
#![no_main]

use embassy_futures::select::Either::{First, Second};
use embassy_futures::select::select;
use embassy_sync::blocking_mutex::raw::ThreadModeRawMutex;
use embassy_sync::channel::Channel;
use embassy_time::Timer;
use heapless::String;
use panic_halt as _;

use embassy_executor::Spawner;
use embassy_futures::join::join3;
use embassy_nrf::config::{Config, HfclkSource};
use embassy_nrf::usb::Driver;
use embassy_nrf::usb::vbus_detect::{HardwareVbusDetect, VbusDetect};
use embassy_nrf::{bind_interrupts, peripherals, usb};
use embassy_usb::Builder;
use embassy_usb::class::cdc_acm::{CdcAcmClass, State};
use embassy_usb::driver::EndpointError;

bind_interrupts!(struct Irqs {
    USBD => usb::InterruptHandler<peripherals::USBD>;
    CLOCK_POWER => usb::vbus_detect::InterruptHandler;
});

static LOG_SIZE: usize = 64;
static LOG: Channel<ThreadModeRawMutex, String<LOG_SIZE>, 32> = Channel::new();

/*

1. https://github.com/embassy-rs/embassy/blob/main/examples/nrf52840/src/bin/pubsub.rs
2. https://github.com/embassy-rs/embassy/blob/main/examples/nrf52840/src/bin/usb_serial_multitask.rs
3. https://github.com/embassy-rs/embassy/blob/main/examples/nrf52840/src/bin/raw_spawn.rs

*/

// https://github.com/embassy-rs/embassy/blob/main/examples/nrf52840/src/bin/pubsub.rs
//

#[embassy_executor::main]
async fn main(_spawner: Spawner) {
    /*
    we can also do the following:
      use embassy_nrf::pac;

      pac::CLOCK.tasks_hfclkstart().write_value(1);
      while pac::CLOCK.events_hfclkstarted().read() != 1 {}
       */
    let mut config = Config::default();
    config.hfclk_source = HfclkSource::ExternalXtal;
    let nn = embassy_nrf::init(config);

    let driver = Driver::new(nn.USBD, Irqs, HardwareVbusDetect::new(Irqs));

    let mut usb_config = embassy_usb::Config::new(0xc0de, 0xcafe);
    usb_config.manufacturer = Some("Indiska");
    usb_config.product = Some("Getting started w Embassy");
    usb_config.serial_number = Some("tyred");
    usb_config.max_power = 100;
    usb_config.max_packet_size_0 = 64;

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
        cdc_acm.wait_connection().await;
        let _ = read_write(&mut cdc_acm).await;
    };

    join3(usb_fut, read_write_fut, write_to_channel()).await;
}

async fn write_to_channel() -> Result<(), heapless::CapacityError> {
    loop {
        Timer::after_secs(10).await;
        let msg = String::<LOG_SIZE>::try_from("Hi from write_to_channel")?;
        LOG.send(msg).await;
    }
}

async fn read_write<'d, V: VbusDetect + 'd>(
    cdc_acm: &mut CdcAcmClass<'d, Driver<'d, V>>,
) -> Result<(), EndpointError> {
    let mut buf = [0u8; LOG_SIZE];
    loop {
        match select(cdc_acm.read_packet(&mut buf), LOG.receive()).await {
            First(res) => {
                let size = res?;
                let data = &mut buf[..size];
                data.make_ascii_lowercase();
                cdc_acm.write_packet(data).await?;
            }
            Second(msg) => {
                cdc_acm.write_packet(msg.as_bytes()).await?;
            }
        };
    }
}
