fn main() -> std::process::ExitCode {
    eprintln!("pg-agent-pump: {}", pg_agent_pump::SKELETON_STATUS);
    std::process::ExitCode::from(2)
}
