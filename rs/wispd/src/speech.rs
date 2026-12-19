

use std::process::{Command, Stdio};
use std::sync::Mutex;

use crate::config::Cfg;


static PROC: Mutex<Option<u32>> = Mutex::new(None);

fn argv(msg: &str, cmd: &str) -> Option<(String, Vec<String>)> {
    if !cmd.is_empty() {
        let mut parts: Vec<String> =
            cmd.split_whitespace().map(String::from).collect();
        if parts.is_empty() {
            return None;
        }
        if let Some(i) = parts.iter().position(|p| p == "{text}") {
            parts[i] = msg.to_string();
        } else {
            parts.push(msg.to_string());
        }
        let prog = parts.remove(0);
        return Some((prog, parts));
    }
    crate::platform::tts_argv(msg)
}

fn speak_cmd(msg: &str, cmd: &str,
             on_done: Option<Box<dyn FnOnce() + Send>>) -> bool {
    let Some((prog, args)) = argv(msg, cmd) else { return false };
    let Ok(mut child) = Command::new(&prog)
        .args(&args)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
    else {
        return false;
    };
    let pid = child.id();
    {
        let mut g = PROC.lock().unwrap();
        if let Some(old) = g.replace(pid) {
            let _ = Command::new("kill").arg(old.to_string()).status();
        }
    }
    std::thread::spawn(move || {
        let _ = child.wait(); 
        let mut g = PROC.lock().unwrap();
        if *g == Some(pid) {
            *g = None;
        }
        drop(g);
        if let Some(cb) = on_done {
            cb();
        }
    });
    true
}

pub fn speak(msg: &str, cfg: &Cfg,
             on_done: Option<Box<dyn FnOnce() + Send>>) -> bool {
    if !cfg.voice_out || msg.is_empty() {
        return false;
    }
    speak_cmd(msg, &cfg.voice_cmd, on_done)
}

pub fn stop() {
    if let Some(pid) = PROC.lock().unwrap().take() {
        
        let _ = Command::new("kill").arg(pid.to_string()).status();
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use std::sync::mpsc;
    use std::time::Duration;

    fn sleep_script() -> (std::path::PathBuf, String) {
        let dir = std::env::temp_dir()
            .join(format!("wisp-tts-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let p = dir.join("tts.sh");
        std::fs::write(&p, "#!/bin/sh\nsleep 60\n").unwrap();
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(
            &p,
            std::fs::Permissions::from_mode(0o755),
        )
        .unwrap();
        let path = p.to_str().unwrap().to_string();
        (dir, path)
    }

    #[test]
    fn barge_in_and_override() {
        
        let (_d, script) = sleep_script();

        stop();
        assert!(speak_cmd("hi", &script, None));
        assert!(PROC.lock().unwrap().is_some());
        
        assert!(speak_cmd("hi", &format!("{script} {{text}}"), None));
        
        stop();
        assert!(PROC.lock().unwrap().is_none());
        
        let (tx, rx) = mpsc::channel();
        let dir2 = std::env::temp_dir()
            .join(format!("wisp-tts-fast-{}", std::process::id()));
        std::fs::create_dir_all(&dir2).unwrap();
        let p2 = dir2.join("t.sh");
        std::fs::write(&p2, "#!/bin/sh\nexit 0\n").unwrap();
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(
            &p2,
            std::fs::Permissions::from_mode(0o755),
        )
        .unwrap();
        assert!(speak_cmd("hi", p2.to_str().unwrap(),
            Some(Box::new(move || { tx.send(()).unwrap(); }))));
        rx.recv_timeout(Duration::from_secs(5)).unwrap();
        let _ = std::fs::remove_dir_all(&_d);
        let _ = std::fs::remove_dir_all(&dir2);
    }
}
