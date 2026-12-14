"""Core modules for T Personal AI Hub."""
try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass
