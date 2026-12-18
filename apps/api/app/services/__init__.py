"""Deprecated service facades.

The domain services now live in the top-level service packages and are wired
by app.container. These modules only remain so that historical import paths
keep working; they use explicit re-exports rather than wildcard imports.
"""
