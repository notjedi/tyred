//! Turning GATT UUIDs, properties and values into readable text.

use bt_hci::uuid::{BluetoothUuid16, characteristic, service};
use core::fmt::Write;
use heapless::String;
use trouble_host::prelude::{CharacteristicProp, CharacteristicProps, Uuid};

use crate::log::utf8_prefix;

/// Company-owned ("member") 16-bit UUIDs. btuuid only has the SIG-defined lists.
const AMAZON_ALEXA: BluetoothUuid16 = BluetoothUuid16::new(0xfe03);
const GOOGLE_FAST_PAIR: BluetoothUuid16 = BluetoothUuid16::new(0xfe2c);

/// 16/32-bit UUIDs as "0x180f (Battery)"; 128-bit ones in the usual 8-4-4-4-12 form.
pub fn write_uuid<const N: usize>(out: &mut String<N>, uuid: &Uuid) {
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
pub fn write_value<const N: usize>(out: &mut String<N>, id: u16, v: &[u8]) {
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
pub fn write_props<const N: usize>(out: &mut String<N>, props: CharacteristicProps) {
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
