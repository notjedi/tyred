//! GATT client: list a connected device's services and characteristics,
//! and read + decode the standard ones.

use core::fmt::Write;
use embassy_futures::select::select;
use heapless::{String, format};
use nrf_sdc::SoftdeviceController;
use trouble_host::prelude::{
    Characteristic, CharacteristicProp, Connection, DefaultPacketPool, GattClient, Stack, Uuid,
};

use crate::decode::{write_props, write_uuid, write_value};
use crate::log::{LOG_SIZE, log};
use crate::scan::NAME_SIZE;

/// How many GATT services / characteristics per service we have room for.
const SERVICES_MAX: usize = 16;
const CHARS_MAX: usize = 16;
/// Room for one decoded value line: "    = " + a quoted 248-byte name + "\r\n".
const VALUE_LINE_SIZE: usize = 16 + NAME_SIZE;

type Client<'a, 'd> = GattClient<'a, SoftdeviceController<'d>, DefaultPacketPool, SERVICES_MAX>;

/// Print every service and characteristic of `conn`, with decoded values.
pub async fn explore(
    stack: &Stack<'_, SoftdeviceController<'_>, DefaultPacketPool>,
    conn: &Connection<'_, DefaultPacketPool>,
) {
    let client = match GattClient::<_, DefaultPacketPool, SERVICES_MAX>::new(stack, conn).await {
        Ok(client) => client,
        Err(e) => {
            if let Ok(msg) = format!(128; "gatt client failed: {e:?}\r\n") {
                log(&msg).await;
            }
            return;
        }
    };

    // `client.task()` must run alongside: it receives the responses that
    // `services()` / `characteristics()` are waiting for.
    // Whichever finishes first ends the select: normally `discover`.
    select(client.task(), discover(&client)).await;
}

/// Walk all services, then each service's characteristics.
async fn discover(client: &Client<'_, '_>) {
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
                    log_characteristic(client, c).await;
                }
            }
            Err(e) => {
                if let Ok(msg) = format!(128; "  chars failed: {e:?}\r\n") {
                    log(&msg).await;
                }
            }
        }
    }
}

/// Print one characteristic, and its value if it's a readable standard one.
async fn log_characteristic(client: &Client<'_, '_>, c: &Characteristic<[u8]>) {
    let mut line: String<128> = String::new();
    let _ = line.push_str("  chr ");
    write_uuid(&mut line, &c.uuid);
    let _ = write!(line, " handle {} ", c.handle);
    write_props(&mut line, c.props);
    let _ = line.push_str("\r\n");
    log(&line).await;

    // Read and decode the standard (16-bit SIG) ones we can read.
    // Vendor 128-bit ones are skipped: their format is private.
    let Uuid::Uuid16(_) = c.uuid else { return };
    if !c.props.any(&[CharacteristicProp::Read]) {
        return;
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
