//! Native-messaging host for the Wisp browser extension.
//!
//! The browser launches this process over stdio. It checks the extension
//! protocol handshake, relays frames to the browser lane socket, and returns a
//! clear error when Wisp is off or the extension protocol does not match.

use serde_json::{json, Value};
use std::io::{self, Read, Write};
use std::os::unix::net::UnixStream;
use std::path::Path;

pub const PROTOCOL: u32 = 1;
pub const SOCKET_NAME: &str = "browser.sock";
pub const MAX_TO_BROWSER: usize = 1024 * 1024;
pub const MAX_FROM_BROWSER: usize = 16 * 1024 * 1024;

enum FrameError {
    Eof,
    Invalid,
}

fn read_frame<R: Read>(input: &mut R, limit: usize) -> Result<Value, FrameError> {
    let mut head = [0u8; 4];
    let mut got = 0;
    while got < head.len() {
        match input.read(&mut head[got..]) {
            Ok(0) if got == 0 => return Err(FrameError::Eof),
            Ok(0) => return Err(FrameError::Invalid),
            Ok(n) => got += n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(_) => {
                return Err(if got == 0 {
                    FrameError::Eof
                } else {
                    FrameError::Invalid
                })
            }
        }
    }
    let len = u32::from_ne_bytes(head) as usize;
    if len == 0 || len > limit {
        return Err(FrameError::Invalid);
    }
    let mut body = vec![0u8; len];
    input
        .read_exact(&mut body)
        .map_err(|_| FrameError::Invalid)?;
    let value: Value = serde_json::from_slice(&body).map_err(|_| FrameError::Invalid)?;
    if !value.is_object() {
        return Err(FrameError::Invalid);
    }
    Ok(value)
}

fn encode_frame(value: &Value, limit: usize) -> Result<Vec<u8>, ()> {
    let body = serde_json::to_vec(value).map_err(|_| ())?;
    if body.is_empty() || body.len() > limit || body.len() > u32::MAX as usize {
        return Err(());
    }
    let mut out = Vec::with_capacity(4 + body.len());
    out.extend_from_slice(&(body.len() as u32).to_ne_bytes());
    out.extend_from_slice(&body);
    Ok(out)
}

fn write_frame<W: Write>(output: &mut W, value: &Value, limit: usize) -> bool {
    let Ok(frame) = encode_frame(value, limit) else {
        return false;
    };
    output.write_all(&frame).is_ok() && output.flush().is_ok()
}

fn send_error<W: Write>(output: &mut W, code: &str, message: &str) {
    let _ = write_frame(
        output,
        &json!({"t": "error", "code": code, "message": message}),
        MAX_TO_BROWSER,
    );
}

/// Check the first browser frame. `Err((code, message))` is a clear terminal
/// handshake error.
pub fn check_hello(frame: &Value) -> Result<(), (String, String)> {
    let bad = || {
        (
            "bad_hello".to_string(),
            format!("expected hello with v={PROTOCOL}"),
        )
    };
    if frame.get("t").and_then(Value::as_str) != Some("hello") {
        return Err(bad());
    }
    let version = frame.get("v").and_then(Value::as_i64).ok_or_else(bad)?;
    if version < 0 || version != PROTOCOL as i64 {
        return Err((
            "protocol_mismatch".to_string(),
            format!("browser protocol v{version} is not supported; host supports v{PROTOCOL}"),
        ));
    }
    Ok(())
}

fn upstream<R: Read>(mut input: R, mut sock: UnixStream) {
    loop {
        let value = match read_frame(&mut input, MAX_FROM_BROWSER) {
            Ok(value) => value,
            Err(_) => break,
        };
        let Ok(frame) = encode_frame(&value, MAX_FROM_BROWSER) else {
            break;
        };
        if sock.write_all(&frame).is_err() {
            break;
        }
    }
    let _ = sock.shutdown(std::net::Shutdown::Write);
}

fn downstream<W: Write>(mut sock: UnixStream, output: &mut W) -> bool {
    loop {
        let value = match read_frame(&mut sock, MAX_TO_BROWSER) {
            Ok(value) => value,
            Err(_) => return true,
        };
        if !write_frame(output, &value, MAX_TO_BROWSER) {
            return false;
        }
    }
}

/// Relay one native-messaging session. Returns the process exit code.
pub fn relay<R: Read + Send, W: Write>(mut input: R, output: &mut W, socket: &Path) -> i32 {
    let sock = match UnixStream::connect(socket) {
        Ok(sock) => sock,
        Err(_) => {
            send_error(
                output,
                "wisp_unavailable",
                "Wisp is not running, or its browser lane is off.",
            );
            return 0;
        }
    };
    let first = match read_frame(&mut input, MAX_FROM_BROWSER) {
        Ok(frame) => frame,
        Err(FrameError::Eof) => return 0,
        Err(FrameError::Invalid) => {
            send_error(
                output,
                "bad_hello",
                &format!("expected hello with v={PROTOCOL}"),
            );
            return 0;
        }
    };
    if let Err((code, message)) = check_hello(&first) {
        send_error(output, &code, &message);
        return 0;
    }
    let Ok(frame) = encode_frame(&first, MAX_FROM_BROWSER) else {
        send_error(
            output,
            "bad_hello",
            &format!("expected hello with v={PROTOCOL}"),
        );
        return 0;
    };
    let mut sock = sock;
    if sock.write_all(&frame).is_err() {
        send_error(
            output,
            "wisp_unavailable",
            "Wisp is not running, or its browser lane is off.",
        );
        return 0;
    }
    let upstream_sock = match sock.try_clone() {
        Ok(clone) => clone,
        Err(_) => {
            send_error(
                output,
                "wisp_unavailable",
                "Wisp is not running, or its browser lane is off.",
            );
            return 0;
        }
    };
    std::thread::scope(|scope| {
        scope.spawn(move || upstream(input, upstream_sock));
        downstream(sock, output);
    });
    0
}

pub fn nmhost() -> i32 {
    let socket = crate::config::runtime_dir().join(SOCKET_NAME);
    let input = io::BufReader::new(io::stdin());
    let mut output = io::stdout().lock();
    relay(input, &mut output, &socket)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;
    use std::os::unix::net::UnixListener;

    fn framed(value: &Value) -> Vec<u8> {
        encode_frame(value, MAX_FROM_BROWSER).unwrap()
    }

    fn decode(bytes: &[u8]) -> Vec<Value> {
        let mut out = Vec::new();
        let mut at = 0;
        while at + 4 <= bytes.len() {
            let len = u32::from_ne_bytes(bytes[at..at + 4].try_into().unwrap()) as usize;
            at += 4;
            out.push(serde_json::from_slice(&bytes[at..at + len]).unwrap());
            at += len;
        }
        out
    }

    fn temp_socket(tag: &str) -> (std::path::PathBuf, UnixListener) {
        let dir =
            std::env::temp_dir().join(format!("wisp-browser-host-{}-{}", tag, std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("browser.sock");
        let listener = UnixListener::bind(&path).unwrap();
        (dir, listener)
    }

    #[test]
    fn hello_versions_are_checked() {
        assert!(check_hello(&json!({"t": "hello", "v": 1})).is_ok());
        let err = check_hello(&json!({"t": "hello", "v": 99})).unwrap_err();
        assert_eq!(err.0, "protocol_mismatch");
        assert_eq!(
            err.1,
            "browser protocol v99 is not supported; host supports v1"
        );
        let err = check_hello(&json!({"t": "ping"})).unwrap_err();
        assert_eq!(err.0, "bad_hello");
        let err = check_hello(&json!({"t": "hello", "v": "1"})).unwrap_err();
        assert_eq!(err.0, "bad_hello");
    }

    #[test]
    fn unavailable_lane_returns_clear_error() {
        let dir =
            std::env::temp_dir().join(format!("wisp-browser-host-missing-{}", std::process::id()));
        let path = dir.join("browser.sock");
        let mut out = Vec::new();
        let code = relay(
            Cursor::new(framed(&json!({"t": "hello", "v": 1}))),
            &mut out,
            &path,
        );
        assert_eq!(code, 0);
        let frames = decode(&out);
        assert_eq!(frames[0]["code"], "wisp_unavailable");
    }

    #[test]
    fn protocol_mismatch_is_returned_to_the_browser() {
        let (dir, listener) = temp_socket("mismatch");
        let mut out = Vec::new();
        let code = relay(
            Cursor::new(framed(&json!({"t": "hello", "v": 99}))),
            &mut out,
            &dir.join("browser.sock"),
        );
        drop(listener);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(code, 0);
        let frames = decode(&out);
        assert_eq!(frames[0]["t"], "error");
        assert_eq!(frames[0]["code"], "protocol_mismatch");
        assert_eq!(
            frames[0]["message"],
            "browser protocol v99 is not supported; host supports v1"
        );
    }

    #[test]
    fn frames_cross_the_relay_both_ways() {
        let (dir, listener) = temp_socket("relay");
        let server = std::thread::spawn(move || {
            let (mut sock, _) = listener.accept().unwrap();
            let hello = read_frame(&mut sock, MAX_FROM_BROWSER).ok().unwrap();
            assert_eq!(hello["t"], "hello");
            let ping = read_frame(&mut sock, MAX_FROM_BROWSER).ok().unwrap();
            assert_eq!(ping["t"], "ping");
            let reply = json!({"t": "pong"});
            let bytes = encode_frame(&reply, MAX_TO_BROWSER).unwrap();
            sock.write_all(&bytes).unwrap();
        });
        let mut input = Vec::new();
        input.extend(framed(&json!({"t": "hello", "v": 1})));
        input.extend(framed(&json!({"t": "ping"})));
        let mut out = Vec::new();
        let code = relay(Cursor::new(input), &mut out, &dir.join("browser.sock"));
        server.join().unwrap();
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(code, 0);
        let frames = decode(&out);
        assert_eq!(frames, vec![json!({"t": "pong"})]);
    }

    #[test]
    fn frame_limits_match_the_protocol() {
        let big = Value::String("x".repeat(MAX_TO_BROWSER));
        assert!(encode_frame(&json!({"t": "cmd", "x": big}), MAX_TO_BROWSER).is_err());
        let mut raw = (MAX_FROM_BROWSER as u32 + 1).to_ne_bytes().to_vec();
        raw.extend_from_slice(b"{}");
        assert!(matches!(
            read_frame(&mut Cursor::new(raw), MAX_FROM_BROWSER),
            Err(FrameError::Invalid)
        ));
    }

    #[test]
    fn short_reads_still_decode_a_frame() {
        struct OneByte(Cursor<Vec<u8>>);
        impl Read for OneByte {
            fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
                let mut one = [0u8; 1];
                let n = self.0.read(&mut one)?;
                if n == 1 && !buf.is_empty() {
                    buf[0] = one[0];
                    Ok(1)
                } else {
                    Ok(0)
                }
            }
        }
        let bytes = framed(&json!({"t": "hello", "v": 1}));
        let value = read_frame(&mut OneByte(Cursor::new(bytes)), MAX_FROM_BROWSER)
            .ok()
            .unwrap();
        assert_eq!(value["t"], "hello");
    }
}
