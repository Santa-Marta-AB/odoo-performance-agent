def migrate(cr, version):
    # Keep the existing job and its schedule when changing the XML identifier.
    cr.execute("""
        UPDATE ir_model_data SET name = 'ir_cron_collect_snapshot'
        WHERE module = 'santamarta_performance_agent'
          AND name = 'ir_cron_collect_and_transmit'
    """)
