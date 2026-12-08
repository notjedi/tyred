//! Decoding the DJTPMS tyre sensor's advert. No connection needed: the sensor
//! broadcasts its readings in the manufacturer-specific data.
//!
//! Layout from https://github.com/Zen3515/djtpms (custom_components/djtpms/ble.py),
//! checked against our own captures (CRC matched every one):
//!
//! ```text
//! byte  example  meaning
//! 0-1   00 04    CID0 CID1: "company id" bytes, change between packets.
//!                Meaning unknown (seen 00 00/02/04/08/0a; 08/0a at ~0 pressure)
//! 2     1d       battery, 0.1 V (29 = 2.9 V)
//! 3     1c       temperature, °C, signed
//! 4-5   01 4a    pressure, kPa absolute, big-endian (~101 = no pressure)
//! 6     00       flags/unknown, usually 00
//! 7     62       CRC8 over bytes 0..=5
//! 8-13  0c 3d .. sensor id (starts with its MAC address), not decoded
//! ```

use core::fmt;
use trouble_host::advertise::AdStructure;

/// Air pressure at sea level, in kPa. The sensor reports absolute pressure;
/// subtracting this gives the gauge pressure a tyre gauge shows.
const ATMOSPHERE_KPA: u16 = 101;

/// CRC-8 used by DJTPMS: polynomial 0x2F, initial value 0xDF, MSB first,
/// no reflection, no final XOR.
const CRC8_POLY: u8 = 0x2F;
const CRC8_INIT: u8 = 0xDF;

/// One decoded sensor reading.
#[derive(Clone, Copy, PartialEq)]
pub struct Reading {
    /// The two "company id" bytes, as sent. Meaning unknown.
    pub cid: [u8; 2],
    /// Battery voltage in tenths of a volt.
    pub battery_dv: u8,
    pub temp_c: i8,
    /// Absolute pressure in kPa.
    pub pressure_kpa: u16,
}

impl Reading {
    /// Decode a raw advert. None if it has no manufacturer data of the right
    /// length, or if its CRC doesn't match (corrupt packet, or another device).
    pub fn parse(advert: &[u8]) -> Option<Self> {
        let (company, payload) = AdStructure::decode(advert).flatten().find_map(|ad| match ad {
            AdStructure::ManufacturerSpecificData {
                company_identifier,
                payload,
            } => Some((company_identifier, payload)),
            _ => None,
        })?;
        if payload.len() != 12 {
            return None;
        }
        // trouble reads bytes 0-1 as a little-endian u16; undo that to get them back
        // in the order sent. `payload` starts at byte 2.
        let cid = company.to_le_bytes();

        let checked = [cid[0], cid[1], payload[0], payload[1], payload[2], payload[3]];
        if crc8(&checked) != payload[5] {
            return None;
        }

        Some(Self {
            cid,
            battery_dv: payload[0],
            temp_c: payload[1] as i8,
            pressure_kpa: u16::from_be_bytes([payload[2], payload[3]]),
        })
    }

    /// Gauge pressure in tenths of a psi (what a tyre gauge shows). 1 kPa = 0.145 psi.
    pub fn gauge_psi_x10(&self) -> u32 {
        u32::from(self.pressure_kpa.saturating_sub(ATMOSPHERE_KPA)) * 145 / 100
    }
}

/// CRC-8, MSB first: shift each byte in from the top, XOR in the polynomial
/// whenever a 1 falls off the left.
fn crc8(data: &[u8]) -> u8 {
    let mut crc = CRC8_INIT;
    for &byte in data {
        crc ^= byte;
        for _ in 0..8 {
            crc = if crc & 0x80 != 0 {
                (crc << 1) ^ CRC8_POLY
            } else {
                crc << 1
            };
        }
    }
    crc
}

/// "33.2 psi (330 kPa abs) 28 C 2.9 V cid 0004"
impl fmt::Display for Reading {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let psi = self.gauge_psi_x10();
        write!(
            f,
            "{}.{} psi ({} kPa abs) {} C {}.{} V cid {:02x}{:02x}",
            psi / 10,
            psi % 10,
            self.pressure_kpa,
            self.temp_c,
            self.battery_dv / 10,
            self.battery_dv % 10,
            self.cid[0],
            self.cid[1],
        )
    }
}
