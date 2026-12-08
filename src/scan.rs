//! Scanning: a table of nearby devices built from advertising reports,
//! and the target sensor's readings decoded from its adverts.

use bt_hci::param::{BdAddr, FilterDuplicates, LeExtAdvReport, LeExtAdvReportsIter};
use core::cell::{Cell, RefCell};
use core::fmt::Write;
use embassy_time::Instant;
use heapless::format;
use heapless::String;
use heapless::index_map::FnvIndexMap;
use nrf_sdc::SoftdeviceController;
use trouble_host::advertise::AdStructure;
use trouble_host::connection::ScanConfig;
use trouble_host::prelude::{Central, DefaultPacketPool, EventHandler};
use trouble_host::scan::Scanner;

use crate::log::{LOG_SIZE, Mac, log, log_chunked, utf8_prefix};
use crate::tpms::Reading;

/// How many devices we remember. Must be a power of two (heapless index map).
const DEVICES_MAX: usize = 16;
/// Longest name we keep, in bytes: the Bluetooth spec's max device name length.
pub const NAME_SIZE: usize = 248;
/// Room for one full device line before it's split into LOG_SIZE chunks:
/// address (17) + rssi (5) + " C" (2) + company (5) + space (1) + name + "\r\n" (2).
const LINE_SIZE: usize = 32 + NAME_SIZE;

/// Which device to watch while scanning.
#[derive(Clone, Copy)]
pub enum Target<'a> {
    /// Match the advertised local name exactly.
    Name(&'a str),
    /// Match the device address.
    #[allow(dead_code)] // main uses Name for now
    Addr(BdAddr),
}

/// Scan forever. `handler` (the one the runner is feeding) logs `target` once
/// when found, and its sensor reading whenever it changes. Others aren't logged.
pub async fn watch<'a>(
    central: &mut Central<'_, SoftdeviceController<'_>, DefaultPacketPool>,
    handler: &ScanHandler<'a>,
    target: Target<'a>,
) {
    handler.target.set(Some(target));

    let scan_config = ScanConfig {
        // Our device table dedupes. The controller's filter would also drop
        // repeat adverts, and we need every one to see readings change.
        filter_duplicates: FilterDuplicates::Disabled,
        ..Default::default()
    };
    let mut scanner = Scanner::new(central);
    let Ok(_session) = scanner.scan_ext(&scan_config).await else {
        log("scan failed\r\n").await;
        return;
    };
    log("scanning\r\n").await;
    // Keep `_session` alive: dropping it stops the scan.
    core::future::pending::<()>().await;
}

/// Everything we know about one advertiser, merged from all the reports it sends.
#[derive(Debug)]
struct Device {
    /// Signal strength of the latest report, in dBm (closer to 0 = nearer).
    rssi: i8,
    /// Transmit power the device says it uses, if it told us.
    tx_power: Option<i8>,
    /// Whether it accepts connections.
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
                AdStructure::ManufacturerSpecificData {
                    company_identifier, ..
                } => {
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

/// Scan event handler: keeps a table of devices keyed by address,
/// and logs the target sensor's reading whenever it changes.
pub struct ScanHandler<'a> {
    devices: RefCell<FnvIndexMap<BdAddr, Device, DEVICES_MAX>>,
    /// The sensor whose readings we log. Set by `watch`.
    target: Cell<Option<Target<'a>>>,
    /// Last reading logged, so only changes are printed.
    last: Cell<Option<Reading>>,
}

impl ScanHandler<'_> {
    pub fn new() -> Self {
        Self {
            devices: RefCell::new(FnvIndexMap::new()),
            target: Cell::new(None),
            last: Cell::new(None),
        }
    }

    /// Whether `report` (merged into `dev`) comes from the target sensor.
    fn is_target(&self, report: &LeExtAdvReport, dev: &Device) -> bool {
        match self.target.get() {
            Some(Target::Name(name)) => dev.name.as_deref() == Some(name),
            Some(Target::Addr(addr)) => report.addr == addr,
            None => false,
        }
    }

    /// Log the target sensor's reading if it changed.
    fn log_reading(&self, report: &LeExtAdvReport) {
        // Scan responses carry no reading; they're skipped here.
        let Some(reading) = Reading::parse(report.data) else {
            return;
        };
        if self.last.get() == Some(reading) {
            return;
        }
        self.last.set(Some(reading));
        if let Ok(msg) = format!(LOG_SIZE; "{reading}\r\n") {
            log_chunked(&msg);
        }
    }
}

impl EventHandler for ScanHandler<'_> {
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
                // Every device is still tracked (we need its name to match it),
                // but only the target is logged.
                if !self.is_target(&report, dev) {
                    continue;
                }
                // A device's first report often has no name yet, so it can't match;
                // it gets logged here once the name is learned.
                if is_new || learned {
                    log_device(&report.addr, dev);
                }
                self.log_reading(&report);
            }
        }
    }
}

/// Same as `log_device`, but prints every field via `#[derive(Debug)]`:
/// "aa:bb:cc:dd:ee:ff Device { rssi: -60, tx_power: None, ... }".
/// Debug output is wordier (and escapes the name), so it gets a bigger buffer.
#[allow(dead_code)] // kept for debugging; swap it in where log_device is called
fn log_device_debug(addr: &BdAddr, dev: &Device) {
    if let Ok(msg) = format!(512; "{} {:?}\r\n", Mac(addr), dev) {
        log_chunked(&msg);
    }
}

/// One line per device: "aa:bb:cc:dd:ee:ff -60 C 004c name". C = connectable.
/// Lines longer than LOG_SIZE (long names) go out in several chunks.
fn log_device(addr: &BdAddr, dev: &Device) {
    let Ok(mut msg) = format!(LINE_SIZE; "{} {}", Mac(addr), dev.rssi) else {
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
