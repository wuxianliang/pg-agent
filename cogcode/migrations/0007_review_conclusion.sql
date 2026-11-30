-- 0007: review conclusions include APPROVE; findings keep their own closed
-- four-class vocabulary.  The report row remains immutable.
alter table review_reports
    drop constraint if exists review_reports_decision_check;
alter table review_reports
    add constraint review_reports_decision_check
    check (decision in ('APPROVE', 'CONTEST', 'ESCALATE', 'PROPOSE_FIX', 'DECLINE'));
