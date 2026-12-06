//! USB CDC ACM serial port: prints everything queued in `LOG` and echoes
//! back what you type (lowercased).

use embassy_futures::join::join3;
use embassy_futures::select::{Either, select};
use embassy_nrf::usb::Driver;
use embassy_nrf::usb::vbus_detect::{SoftwareVbusDetect, VbusDetect};
use embassy_nrf::{Peri, pac, peripherals};
use embassy_time::Timer;
use embassy_usb::Builder;
use embassy_usb::class::cdc_acm::{CdcAcmClass, State};
use embassy_usb::driver::EndpointError;

use crate::Irqs;
use crate::log::{LOG, LOG_SIZE};

/// Set up USB and run it forever.
pub async fn run(usbd: Peri<'static, peripherals::USBD>) {
    let software_vbus_detect = SoftwareVbusDetect::new(false, false);
    let driver = Driver::new(usbd, Irqs, &software_vbus_detect);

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

    join3(usb_fut, read_write_fut, vbus_detect_fut).await;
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
