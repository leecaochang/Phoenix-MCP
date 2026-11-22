"""Health checkup: an administrator-started, read-only scan of the installation and its fixes.

The scan runs as a short-lived internal grant that no bearer token reaches. Findings are
ranked in code; a fix is only ever proposed through an approval that names its finding.
"""
