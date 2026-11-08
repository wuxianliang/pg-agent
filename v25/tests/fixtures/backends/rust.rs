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
        "invoke" => format!("{{\"meta\":{{}},\"value\":{{\"operation\":\"invoke\",\"tool\":\"fixture\"}}}}"),
        "release" => "{\"released\":true}".to_string(),
        "inspect" => "{\"observed\":\"known\"}".to_string(),
        _ => std::process::exit(2),
    };
    println!("{{\"ok\":true,\"result\":{},\"v\":2}}", result);
}
