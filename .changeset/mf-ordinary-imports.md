---
---

Avoid building virtual paths and allocating a prefix for each remote alias when resolving ordinary imports. Remote imports still require a slash after the alias, and shared imports keep their existing virtual paths.

This optimization is in the private native plugin. It takes effect in the next bundled Module Federation candidate and requires no separate public package version.
