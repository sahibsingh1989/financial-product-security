"""Enforce posting shape, immutability and balance reconciliation at commit."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("""
        INSERT INTO accounts (id, user_id, owner, currency, balance_cents, created_at)
        VALUES ('system_funding', NULL, 'Simulation funding', 'USD', 0, CURRENT_TIMESTAMP)
        ON CONFLICT (id) DO NOTHING
    """)
    op.execute("""
        CREATE FUNCTION immutable_posting() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Posted records are immutable' USING ERRCODE = '23514';
        END $$;
    """)
    for table in ("ledger_entries", "transactions"):
        op.execute(f"""CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON {table}
                     FOR EACH ROW EXECUTE FUNCTION immutable_posting()""")
    op.execute("""
        CREATE FUNCTION verified_posting() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE payment transactions%ROWTYPE;
        BEGIN
            IF TG_TABLE_NAME = 'transactions' THEN
                payment := NEW;
            ELSE
                SELECT * INTO STRICT payment FROM transactions WHERE id = NEW.transaction_id;
            END IF;
            IF (SELECT count(*) FROM ledger_entries WHERE transaction_id = payment.id) <> 2
                OR NOT EXISTS (SELECT 1 FROM ledger_entries WHERE transaction_id = payment.id
                     AND account_id = payment.source_id AND change_cents = -payment.amount_cents)
                OR NOT EXISTS (SELECT 1 FROM ledger_entries WHERE transaction_id = payment.id
                     AND account_id = payment.destination_id AND change_cents = payment.amount_cents)
            THEN
                RAISE EXCEPTION 'Invalid ledger legs' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
    """)
    for table in ("transactions", "ledger_entries"):
        op.execute(f"""CREATE CONSTRAINT TRIGGER legs_{table} AFTER INSERT ON {table}
                    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION verified_posting()""")
    op.execute("""
        CREATE FUNCTION reconciled_balance() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE wallet text;
        BEGIN
            IF TG_TABLE_NAME = 'accounts' THEN wallet := NEW.id;
            ELSE wallet := NEW.account_id;
            END IF;
            IF (SELECT balance_cents FROM accounts WHERE id=wallet)
                IS DISTINCT FROM
               (SELECT COALESCE(SUM(change_cents),0) FROM ledger_entries WHERE account_id=wallet)
            THEN RAISE EXCEPTION 'Account and ledger disagree' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
    """)
    op.execute("""CREATE CONSTRAINT TRIGGER reconcile_balance AFTER INSERT OR UPDATE ON accounts
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION reconciled_balance()""")
    op.execute("""CREATE CONSTRAINT TRIGGER reconcile_leg AFTER INSERT ON ledger_entries
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION reconciled_balance()""")


def downgrade():
    for table in ("transactions", "ledger_entries"):
        op.execute(f"DROP TRIGGER legs_{table} ON {table}")
        op.execute(f"DROP TRIGGER immutable_{table} ON {table}")
    op.execute("DROP TRIGGER reconcile_balance ON accounts")
    op.execute("DROP TRIGGER reconcile_leg ON ledger_entries")
    op.execute("DROP FUNCTION reconciled_balance()")
    op.execute("DROP FUNCTION verified_posting()")
    op.execute("DROP FUNCTION immutable_posting()")
    op.execute(
        "DELETE FROM accounts WHERE id='system_funding' AND NOT EXISTS (SELECT 1 FROM ledger_entries WHERE account_id='system_funding')"
    )
