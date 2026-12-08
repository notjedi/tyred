//! BLE: SoftDevice Controller setup, the trouble host stack, and scanning
//! for the tyre sensor's adverts.

use embassy_futures::join::join3;
use embassy_nrf::mode::Async;
use embassy_nrf::rng::Rng;
use heapless::format;
use nrf_mpsl::MultiprotocolServiceLayer;
use nrf_sdc::SoftdeviceController;
use trouble_host::prelude::DefaultPacketPool;
use trouble_host::{Address, HostResources};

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
/// MPSL, the host runner (feeding scan reports to ScanHandler), and the scan.
pub async fn run(mpsl: &MultiprotocolServiceLayer<'_>, sdc: Sdc<'_>, target: Target<'_>) {
    let addr = Address::random([0xff, 0x8f, 0x1b, 0x05, 0xe4, 0xff]);
    let mut resources =
        HostResources::<DefaultPacketPool, CONNECTIONS_MAX, L2CAP_CHANNELS_MAX>::new();
    let stack = trouble_host::new(sdc, &mut resources)
        .set_random_address(addr)
        .build();
    let (mut central, mut runner) = (stack.central(), stack.runner());

    // Others see our address in our scan requests, since active scanning asks devices for more data.
    if let Ok(msg) = format!(LOG_SIZE; "our addr: {}\r\n", Mac(&addr.addr)) {
        log(&msg).await;
    }

    // The sensor broadcasts its readings in its adverts, so scanning is all we need.
    let handler = ScanHandler::new();
    join3(
        mpsl.run(),
        runner.run_with_handler(&handler),
        scan::watch(&mut central, &handler, target),
    )
    .await;
}
