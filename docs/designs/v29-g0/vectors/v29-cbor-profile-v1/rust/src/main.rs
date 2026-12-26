use std::env;
use std::fs;
use std::process::ExitCode;

mod cbor;
mod sha256;

fn main() -> ExitCode {
    let args: Vec<String> = env::args().collect();
    if args.len() != 4 {
        eprintln!("usage: cbor-golden <profile|envelope> <input-file> <canonical-output-file>");
        return ExitCode::from(2);
    }
    let layer = &args[1];
    if layer != "profile" && layer != "envelope" {
        eprintln!("unknown layer: {}", layer);
        return ExitCode::from(2);
    }
    let input_path = &args[2];
    let output_path = &args[3];

    let data = match fs::read(input_path) {
        Ok(data) => data,
        Err(error) => {
            eprintln!("read error: {}", error);
            return ExitCode::from(2);
        }
    };

    let input_sha = sha256::hex(&sha256::sha256(&data));
    match cbor::process(layer, &data) {
        Ok(canonical) => {
            if let Err(error) = fs::write(output_path, &canonical) {
                eprintln!("write error: {}", error);
                return ExitCode::from(2);
            }
            let canonical_sha = sha256::hex(&sha256::sha256(&canonical));
            println!(
                "{{\"implementation\":\"rust-host\",\"layer\":\"{}\",\"input_len\":{},\"input_sha256\":\"{}\",\"status\":\"accept\",\"canonical_len\":{},\"canonical_sha256\":\"{}\"}}",
                layer,
                data.len(),
                input_sha,
                canonical.len(),
                canonical_sha
            );
            ExitCode::SUCCESS
        }
        Err(error) => {
            println!(
                "{{\"implementation\":\"rust-host\",\"layer\":\"{}\",\"input_len\":{},\"input_sha256\":\"{}\",\"status\":\"reject\",\"error_category\":\"{}\"}}",
                layer,
                data.len(),
                input_sha,
                error.category()
            );
            ExitCode::SUCCESS
        }
    }
}
