use crate::db::RecoveryReport;
use crate::dispatch::OwnerStopCause;
use crate::journal::HostJournal;
use crate::types::{ExactInteger, RoundStats};
use crate::worker::add_exact;

#[derive(Clone, Debug)]
pub struct RecoveryValidation {
    pub commands: ExactInteger,
    pub applied: ExactInteger,
    pub has_more: bool,
    pub manual_debt: ExactInteger,
}

/// Consume an already parsed HostDb recovery report. Parsing, malformed rows,
/// duplicate effect rejection and domain errors remain at the HostDb boundary.
pub fn validate_recovery(
    report: &RecoveryReport,
    stats: &mut RoundStats,
) -> Result<RecoveryValidation, OwnerStopCause> {
    if report.applied > 16 {
        return Err(OwnerStopCause::RecoveryMalformed);
    }
    add_exact(&mut stats.recovery_commands, 1);
    add_exact(&mut stats.recovered, 1);
    add_exact(&mut stats.recovery_applied, report.applied as i64);
    stats.recovery_has_more = report.has_more;
    Ok(RecoveryValidation {
        commands: 1.into(),
        applied: (report.applied as i64).into(),
        has_more: report.has_more,
        manual_debt: report.manual_debt.clone(),
    })
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct JournalRecoverySets {
    pub prepared_without_dispatch: Vec<String>,
    pub pending_settlements: Vec<String>,
    pub unfinished_dispatches: Vec<String>,
}

/// Directly reuse the three frozen HostJournal recovery queries. No second
/// ordering, exclusion or deduplication implementation exists here.
pub fn journal_recovery_sets(journal: &HostJournal) -> JournalRecoverySets {
    let text = |values: Vec<crate::journal::JournalText>| {
        values
            .into_iter()
            .map(|value| {
                value
                    .codepoints()
                    .iter()
                    .filter_map(|point| char::from_u32(*point))
                    .collect::<String>()
            })
            .collect()
    };
    JournalRecoverySets {
        prepared_without_dispatch: text(journal.prepared_without_dispatch()),
        pending_settlements: text(journal.pending_settlements()),
        unfinished_dispatches: text(journal.unfinished_dispatches()),
    }
}
