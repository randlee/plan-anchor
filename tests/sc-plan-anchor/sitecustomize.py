"""run_test_child puts this directory on Python children's startup path."""
try:
    import offline_network
except Exception as error:
    # Python otherwise reports a sitecustomize error and continues unguarded.
    raise SystemExit(f"cannot install offline network guard: {error}") from error
