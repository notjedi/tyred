//! Decoding the DJTPMS tyre sensor's advert. No connection needed: the sensor
//! broadcasts its readings in the manufacturer-specific data.
//!
//! Layout, worked out from captured adverts (not from any spec):
//!
//! ```text
//! byte  example  meaning
//! 0     00       always 00            ┐ where the 2-byte "company id" would be
//! 1     04       status flags         ┘ (unknown bits; 08/0a seen at ~0 pressure)
//! 2     1d       battery, 0.1 V       (29 = 2.9 V)
//! 3     1c       temperature, °C
//! 4-5   01 4a    pressure, kPa absolute, big-endian (~101 = no pressure)
//! 6     00       always 00
//! 7     62       changes every packet: checksum or counter, unknown
//! 8-13  0c 3d .. sensor id (starts with its MAC address)
//! ```

use core::fmt;
use trouble_host::advertise::AdStructure;

/// Air pressure at sea level, in kPa. The sensor reports absolute pressure;
/// subtracting this gives the gauge pressure a tyre gauge shows.
const ATMOSPHERE_KPA: u16 = 101;

/// One decoded sensor reading.
#[derive(Clone, Copy, PartialEq)]
pub struct Reading {
    pub flags: u8,
    /// Battery voltage in tenths of a volt.
    pub battery_dv: u8,
    pub temp_c: u8,
    /// Absolute pressure in kPa.
    pub pressure_kpa: u16,
}

impl Reading {
    /// Decode a raw advert. None if it has no manufacturer data of the right length.
    pub fn parse(advert: &[u8]) -> Option<Self> {
        let (company, payload) = AdStructure::decode(advert).flatten().find_map(|ad| match ad {
            AdStructure::ManufacturerSpecificData {
                company_identifier,
                payload,
            } => Some((company_identifier, payload)),
            _ => None,
        })?;
        // trouble splits off bytes 0-1 as a little-endian company id, so byte 1
        // (the flags) is its high byte. `payload` starts at byte 2.
        if payload.len() != 12 {
            return None;
        }
        Some(Self {
            flags: (company >> 8) as u8,
            battery_dv: payload[0],
            temp_c: payload[1],
            pressure_kpa: u16::from_be_bytes([payload[2], payload[3]]),
        })
    }

    /// Gauge pressure in tenths of a psi (what a tyre gauge shows). 1 kPa = 0.145 psi.
    pub fn gauge_psi_x10(&self) -> u32 {
        u32::from(self.pressure_kpa.saturating_sub(ATMOSPHERE_KPA)) * 145 / 100
    }
}

/// "33.2 psi (330 kPa abs) 28 C 2.9 V flags 00"
impl fmt::Display for Reading {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let psi = self.gauge_psi_x10();
        write!(
            f,
            "{}.{} psi ({} kPa abs) {} C {}.{} V flags {:02x}",
            psi / 10,
            psi % 10,
            self.pressure_kpa,
            self.temp_c,
            self.battery_dv / 10,
            self.battery_dv % 10,
            self.flags,
        )
    }
}
