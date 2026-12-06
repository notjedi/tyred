//! Text logging over USB serial: everything goes through the `LOG` channel,
//! which the USB task drains (see `usb::read_write`).

use bt_hci::param::BdAddr;
use core::fmt;
use embassy_sync::blocking_mutex::raw::ThreadModeRawMutex;
use embassy_sync::channel::Channel;
use heapless::String;

/// One USB packet. Longer text is split into pieces of this size.
pub const LOG_SIZE: usize = 64;
pub static LOG: Channel<ThreadModeRawMutex, String<LOG_SIZE>, 32> = Channel::new();

/// Queue text of any length for USB, in LOG_SIZE pieces.
/// Waits when the queue is full, so nothing is dropped (unlike `log_chunked`).
pub async fn log(msg: &str) {
    let mut rest = msg;
    while !rest.is_empty() {
        let (head, tail) = split_chunk(rest);
        if let Ok(s) = String::try_from(head) {
            LOG.send(s).await;
        }
        rest = tail;
    }
}

/// Send text of any length through LOG in LOG_SIZE pieces, without waiting.
/// For sync code (the scan handler); drops pieces if the queue is full.
/// Cuts only on char boundaries, so a multi-byte char is never split across two pieces.
pub fn log_chunked(s: &str) {
    let mut rest = s;
    while !rest.is_empty() {
        let (head, tail) = split_chunk(rest);
        if let Ok(chunk) = String::try_from(head) {
            let _ = LOG.try_send(chunk);
        }
        rest = tail;
    }
}

/// Split off the first LOG_SIZE bytes of `s`, without cutting a multi-byte char in half.
fn split_chunk(s: &str) -> (&str, &str) {
    let mut end = s.len().min(LOG_SIZE);
    while !s.is_char_boundary(end) {
        end -= 1;
    }
    s.split_at(end)
}

/// First `max` bytes of `bytes` as text, without cutting a multi-byte char in half.
pub fn utf8_prefix(bytes: &[u8], max: usize) -> &str {
    let b = &bytes[..bytes.len().min(max)];
    match core::str::from_utf8(b) {
        Ok(s) => s,
        // Keep only the valid part (a cut emoji, or a device sending junk).
        Err(e) => core::str::from_utf8(&b[..e.valid_up_to()]).unwrap_or(""),
    }
}

/// Formats an address the usual way, "aa:bb:cc:dd:ee:ff".
/// Bytes are stored little-endian, so they're printed back to front.
pub struct Mac<'a>(pub &'a BdAddr);

impl fmt::Display for Mac<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let a = self.0.raw();
        write!(
            f,
            "{:02x}:{:02x}:{:02x}:{:02x}:{:02x}:{:02x}",
            a[5], a[4], a[3], a[2], a[1], a[0]
        )
    }
}
