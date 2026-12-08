//! BLE: SoftDevice Controller setup, the trouble host stack, and the
//! scan → connect → GATT explore flow.

use embassy_futures::join::join3;
use embassy_nrf::mode::Async;
use embassy_nrf::rng::Rng;
use embassy_time::{Duration, with_timeout};
use heapless::format;
use nrf_mpsl::MultiprotocolServiceLayer;
use nrf_sdc::SoftdeviceController;
use trouble_host::connection::{ConnectConfig, ScanConfig};
use trouble_host::prelude::{
    Central, Connection, ConnectionEvent, DefaultPacketPool, IoCapabilities, Stack,
};
use trouble_host::{Address, HostResources};

use crate::gatt;
use crate::log::{LOG_SIZE, Mac, log};
use crate::scan::{self, ScanHandler, Target};

/// Bytes the SDC needs for the features turned on in `build_sdc`.
/// Get it from `Builder::required_memory()` whenever those features change.
// pub const SDC_MEM_SIZE: usize = 1520; // for legacy
// pub const SDC_MEM_SIZE: usize = 2784; // w peripheral and adv count
// pub const SDC_MEM_SIZE: usize = 2368; // central + scan + ext scan (invalid combo per sdc.h)
// Generous until measured: main logs the real requirement at boot ("sdc mem").
pub const SDC_MEM_SIZE: usize = 4096;

const CONNECTIONS_MAX: usize = 1;
const L2CAP_CHANNELS_MAX: usize = 2;

type Sdc<'d> = SoftdeviceController<'d>;

/// Configure the SoftDevice Controller for extended scanning + one central connection.
/// Also returns how many bytes of `mem` it needs, so SDC_MEM_SIZE can be tuned.
pub fn build_sdc<'d, const N: usize>(
    p: nrf_sdc::Peripherals<'d>,
    rng: &'d mut Rng<'static, Async>,
    mpsl: &'d MultiprotocolServiceLayer<'_>,
    mem: &'d mut nrf_sdc::Mem<N>,
) -> Result<(Sdc<'d>, usize), nrf_sdc::Error> {
    // Initialize the SoftDevice Controller.
    // sdc.h: support_ext_central covers extended scanner + initiator + central, and
    // "shall not be called together with" support_scan / support_ext_scan.
    let builder = nrf_sdc::Builder::new()?
        // .support_central()
        // .support_scan()
        // .support_ext_scan()
        .support_ext_central()
        .central_count(1)?
        .peripheral_count(0)?
        .adv_count(0)?;

    let required_mem = builder.required_memory()?;
    // log(format!(LOG_SIZE; "required_mem: {required_mem}\r\n").unwrap().as_str()).await;

    Ok((builder.build(p, rng, mpsl, mem)?, required_mem))
}

/// Build the host stack on top of `sdc` and run everything BLE forever:
/// MPSL, the host runner (feeding scan reports to ScanHandler), and `explore_target`.
pub async fn run(mpsl: &MultiprotocolServiceLayer<'_>, sdc: Sdc<'_>, target: Target<'_>) {
    let addr = Address::random([0xff, 0x8f, 0x1b, 0x05, 0xe4, 0xff]);
    let mut resources =
        HostResources::<DefaultPacketPool, CONNECTIONS_MAX, L2CAP_CHANNELS_MAX>::new();
    let stack = trouble_host::new(sdc, &mut resources)
        .set_random_address(addr)
        // Claim a keyboard: a peer with a display then asks us to type its passkey,
        // which gives an authenticated (MITM-protected) link. With no IO at all
        // only "Just Works" is possible, which some characteristics refuse (ATT error 5).
        .set_io_capabilities(IoCapabilities::KeyboardOnly)
        .build();
    let (mut central, mut runner) = (stack.central(), stack.runner());

    // Others see our address in our scan requests, since active scanning asks devices for more data.
    if let Ok(msg) = format!(LOG_SIZE; "our addr: {}\r\n", Mac(&addr.addr)) {
        log(&msg).await;
    }

    let handler = ScanHandler::new();
    join3(
        mpsl.run(),
        runner.run_with_handler(&handler),
        explore_target(&stack, &mut central, &handler, target),
    )
    .await;
}

/// Scan until `target` shows up, connect to it, list its GATT services and
/// characteristics, then disconnect. The other futures keep running afterwards.
async fn explore_target<'a>(
    stack: &Stack<'_, Sdc<'_>, DefaultPacketPool>,
    central: &mut Central<'_, Sdc<'_>, DefaultPacketPool>,
    handler: &ScanHandler<'a>,
    target: Target<'a>,
) {
    // 1. Scan until the handler signals the target's address.
    let Some(target) = scan::find_target(central, handler, target).await else {
        return;
    };

    // 2. Connect to exactly that address.
    log("target found, connecting\r\n").await;
    let Some(conn) = connect(central, target).await else {
        return;
    };
    log("connected\r\n").await;

    // 3. Pair, so protected characteristics become readable.
    //    Explore even if pairing fails: the open characteristics still work.
    pair(&conn).await;

    // 4. GATT discovery.
    gatt::explore(stack, &conn).await;

    log("done, disconnecting\r\n").await;
    conn.disconnect();

    // 5. Keep scanning, so the handler logs the target's advert payload as it changes.
    scan::watch(central).await;
}

/// Pair with the connected peer. Logs the outcome; true if pairing completed.
async fn pair(conn: &Connection<'_, DefaultPacketPool>) -> bool {
    if let Err(e) = conn.request_security() {
        if let Ok(msg) = format!(LOG_SIZE; "pair request failed: {e:?}\r\n") {
            log(&msg).await;
        }
        return false;
    }
    log("pairing\r\n").await;
    loop {
        match conn.next().await {
            // The peer shows a passkey and wants us to type it. We have no keyboard,
            // so try 000000, a common default. Wrong guess → PairingFailed.
            ConnectionEvent::PassKeyInput => {
                log("passkey asked, sending 000000\r\n").await;
                let _ = conn.pass_key_input(0);
            }
            // Numeric comparison: both sides show a number and the user says "same".
            // Nobody can look, so just accept.
            ConnectionEvent::PassKeyConfirm(key) => {
                if let Ok(msg) = format!(LOG_SIZE; "passkey confirm {key:?}, accepting\r\n") {
                    log(&msg).await;
                }
                let _ = conn.pass_key_confirm();
            }
            ConnectionEvent::PassKeyDisplay(key) => {
                if let Ok(msg) = format!(LOG_SIZE; "passkey display {key:?}\r\n") {
                    log(&msg).await;
                }
            }
            // EncryptedAuthenticated = MITM-protected; Encrypted = Just Works.
            ConnectionEvent::PairingComplete { security_level, .. } => {
                if let Ok(msg) = format!(LOG_SIZE; "paired: {security_level:?}\r\n") {
                    log(&msg).await;
                }
                return true;
            }
            ConnectionEvent::PairingFailed(e) => {
                if let Ok(msg) = format!(LOG_SIZE; "pairing failed: {e:?}\r\n") {
                    log(&msg).await;
                }
                return false;
            }
            ConnectionEvent::Disconnected { .. } => {
                log("disconnected while pairing\r\n").await;
                return false;
            }
            _ => {}
        }
    }
}

/// Connect to `target`, giving up after 10 s.
async fn connect<'s>(
    central: &mut Central<'s, Sdc<'_>, DefaultPacketPool>,
    target: Address,
) -> Option<Connection<'s, DefaultPacketPool>> {
    let accept_list = [target];
    let config = ConnectConfig {
        scan_config: ScanConfig {
            filter_accept_list: &accept_list,
            ..Default::default()
        },
        connect_params: Default::default(),
    };
    // Extended scanning was used, so connect with the extended command too
    // (the BT spec rejects mixing legacy and extended commands).
    match with_timeout(Duration::from_secs(10), central.connect_ext(&config)).await {
        Ok(Ok(conn)) => Some(conn),
        Ok(Err(e)) => {
            if let Ok(msg) = format!(128; "connect failed: {e:?}\r\n") {
                log(&msg).await;
            }
            None
        }
        Err(_) => {
            log("connect timed out\r\n").await;
            None
        }
    }
}
