//! Scanning: a table of nearby devices built from advertising reports,
//! and picking the target device out of it.

use bt_hci::param::{BdAddr, FilterDuplicates, LeExtAdvReport, LeExtAdvReportsIter};
use core::cell::{Cell, RefCell};
use core::fmt::Write;
use embassy_sync::blocking_mutex::raw::ThreadModeRawMutex;
use embassy_sync::signal::Signal;
use embassy_time::Instant;
use heapless::index_map::FnvIndexMap;
use heapless::{String, Vec, format};
use nrf_sdc::SoftdeviceController;
use trouble_host::Address;
use trouble_host::advertise::AdStructure;
use trouble_host::connection::ScanConfig;
use trouble_host::prelude::{Central, DefaultPacketPool, EventHandler};
use trouble_host::scan::Scanner;

use crate::log::{Mac, log, log_chunked, utf8_prefix};

/// How many devices we remember. Must be a power of two (heapless index map).
const DEVICES_MAX: usize = 16;
/// Longest name we keep, in bytes: the Bluetooth spec's max device name length.
pub const NAME_SIZE: usize = 248;
/// Room for one full device line before it's split into LOG_SIZE chunks:
/// address (17) + rssi (5) + " C" (2) + company (5) + space (1) + name + "\r\n" (2).
const LINE_SIZE: usize = 32 + NAME_SIZE;

/// The scan handler (sync) hands the target's address to the BLE future (async) through this.
static TARGET: Signal<ThreadModeRawMutex, Address> = Signal::new();

/// Which device to look for while scanning.
#[derive(Clone, Copy)]
pub enum Target<'a> {
    /// Match the advertised local name exactly.
    Name(&'a str),
    /// Match the device address.
    #[allow(dead_code)] // main uses Name for now
    Addr(BdAddr),
}

/// Scan until `handler` spots `target` (connectable only), then stop scanning
/// and return its address. `handler` must be the one the runner is feeding.
pub async fn find_target<'a>(
    central: &mut Central<'_, SoftdeviceController<'_>, DefaultPacketPool>,
    handler: &ScanHandler<'a>,
    target: Target<'a>,
) -> Option<Address> {
    // Clear any address left from an earlier search, then start looking.
    TARGET.reset();
    handler.want.set(Some(target));
    // Log this device's advert payload from now on, even after it's found.
    handler.watch.set(Some(target));

    let scan_config = ScanConfig {
        // Our device table dedupes now. The controller's filter would also drop
        // repeat scan responses, so names are lost once a device is evicted.
        filter_duplicates: FilterDuplicates::Disabled,
        ..Default::default()
    };
    let mut scanner = Scanner::new(central);
    let Ok(session) = scanner.scan_ext(&scan_config).await else {
        log("scan failed\r\n").await;
        return None;
    };
    let target = TARGET.wait().await;
    // Dropping the session only *requests* a stop; the runner disables
    // scanning later. `stop()` waits until the controller has really
    // stopped, otherwise connecting gets "Command Disallowed".
    session.stop().await;
    Some(target)
}

/// Scan forever. The handler keeps logging the watched device's advert payload.
pub async fn watch(central: &mut Central<'_, SoftdeviceController<'_>, DefaultPacketPool>) {
    let scan_config = ScanConfig {
        filter_duplicates: FilterDuplicates::Disabled,
        ..Default::default()
    };
    let mut scanner = Scanner::new(central);
    let Ok(_session) = scanner.scan_ext(&scan_config).await else {
        log("watch scan failed\r\n").await;
        return;
    };
    log("watching target adverts\r\n").await;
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
/// and signals TARGET when the wanted device shows up.
pub struct ScanHandler<'a> {
    devices: RefCell<FnvIndexMap<BdAddr, Device, DEVICES_MAX>>,
    /// What `find_target` is looking for. Cleared once found, so we only pick it once.
    want: Cell<Option<Target<'a>>>,
    /// Device whose advert payload we log whenever its manufacturer data changes.
    /// Stays set after the target is found.
    watch: Cell<Option<Target<'a>>>,
    /// Last manufacturer data seen from `watch`, to log only changes.
    last_mfg: RefCell<Vec<u8, MFG_MAX>>,
}

impl ScanHandler<'_> {
    pub fn new() -> Self {
        Self {
            devices: RefCell::new(FnvIndexMap::new()),
            want: Cell::new(None),
            watch: Cell::new(None),
            last_mfg: RefCell::new(Vec::new()),
        }
    }

    /// If `report` is from the watched device and its manufacturer data changed,
    /// log the whole advert as raw hex.
    fn log_watched(&self, report: &LeExtAdvReport, dev: &Device) {
        let Some(watch) = self.watch.get() else {
            return;
        };
        let matches = match watch {
            Target::Name(name) => dev.name.as_deref() == Some(name),
            Target::Addr(addr) => report.addr == addr,
        };
        if !matches {
            return;
        }
        // Change detection uses manufacturer data only: scan responses (name only)
        // would otherwise alternate with adverts and log every time.
        let Some(mfg) = mfg_data(report.data) else {
            return;
        };
        let mut last = self.last_mfg.borrow_mut();
        if last.as_slice() == mfg {
            return;
        }
        last.clear();
        let _ = last.extend_from_slice(&mfg[..mfg.len().min(MFG_MAX)]);
        log_advert(report);
    }
}

/// Longest manufacturer data we remember for change detection.
const MFG_MAX: usize = 64;

/// The manufacturer-specific data payload of an advert (company id not included).
fn mfg_data(data: &[u8]) -> Option<&[u8]> {
    AdStructure::decode(data)
        .flatten()
        .find_map(|ad| match ad {
            AdStructure::ManufacturerSpecificData { payload, .. } => Some(payload),
            _ => None,
        })
}

/// "adv -60 02 01 06 07 ff 00 00 12 34 ...": rssi, then the raw advert bytes.
/// Raw layout: [len][type][len-1 bytes of data], repeated. 0xff = manufacturer data.
fn log_advert(report: &LeExtAdvReport) {
    let mut msg: String<LINE_SIZE> = String::new();
    let _ = write!(msg, "adv {}", report.rssi);
    for b in report.data {
        let _ = write!(msg, " {b:02x}");
    }
    let _ = msg.push_str("\r\n");
    log_chunked(&msg);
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
                if is_new || learned {
                    log_device(&report.addr, dev);
                }
                self.log_watched(&report, dev);

                // Pick the target once: it matches and it accepts connections.
                let Some(want) = self.want.get() else {
                    continue;
                };
                let matches = match want {
                    Target::Name(name) => dev.name.as_deref() == Some(name),
                    Target::Addr(addr) => report.addr == addr,
                };
                if matches && dev.connectable {
                    self.want.set(None);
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
