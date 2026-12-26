use std::io::{Read, Write};
use std::net::TcpStream;
use std::os::unix::net::UnixStream;
use std::time::Duration;

fn operation() -> String {
    let mut input = String::new();
    std::io::stdin().read_to_string(&mut input).unwrap();
    for name in ["prepare", "invoke", "release", "inspect"] {
        if input.contains(&format!("\"operation\":\"{}\"", name)) {
            return name.to_string();
        }
    }
    std::process::exit(2)
}

fn json_escape(text: &str) -> String {
    let mut out = String::new();
    for ch in text.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            ch if ch < '\u{20}' => out.push_str(&format!("\\u{:04x}", ch as u32)),
            _ => out.push(ch),
        }
    }
    out
}

fn invoke_result() -> String {
    let args: Vec<String> = std::env::args().collect();
    let argv_json = args
        .iter()
        .map(|arg| format!("\"{}\"", json_escape(arg)))
        .collect::<Vec<_>>()
        .join(",");
    let argv0 = args.first().map(String::as_str).unwrap_or("");
    format!(
        "{{\"meta\":{{\"argc\":{},\"argv\":[{}],\"argv0\":\"{}\",\"pid\":{},\"witness_hold_ms\":1800}},\"value\":{{\"text\":\"invoke:fixture\",\"truncated\":false,\"spill_path\":\"\"}}}}",
        args.len(),
        argv_json,
        json_escape(argv0),
        std::process::id()
    )
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() > 2 && args[1] == "--guard-probe" {
        if args[2] == "inet" {
            match TcpStream::connect_timeout(&"127.0.0.1:0".parse().unwrap(), Duration::from_secs(3)) {
                Err(_) => {
                    let address = format!("127.0.0.1:{}", args[3]);
                    match TcpStream::connect_timeout(&address.parse().unwrap(), Duration::from_secs(3)) {
                        Err(_) => println!("inet_denied"),
                        Ok(_) => std::process::exit(9),
                    }
                }
                Ok(_) => std::process::exit(9),
            }
        } else {
            let mut stream = UnixStream::connect(&args[3]).unwrap();
            stream.write_all(b"ping").unwrap();
            let mut buf = [0u8; 4];
            stream.read_exact(&mut buf).unwrap();
            assert_eq!(&buf, b"ping");
            println!("unix_allowed");
        }
        return;
    }
    let operation = operation();
    let result = match operation.as_str() {
        "prepare" => "{\"prepared\":true}".to_string(),
        "invoke" => invoke_result(),
        "release" => "{\"released\":true}".to_string(),
        "inspect" => "{\"observed\":\"known\"}".to_string(),
        _ => std::process::exit(2),
    };
    println!("{{\"ok\":true,\"result\":{},\"v\":2}}", result);
    if operation == "invoke" {
        std::io::stdout().flush().unwrap();
        std::thread::sleep(Duration::from_millis(1800));
    }
}
