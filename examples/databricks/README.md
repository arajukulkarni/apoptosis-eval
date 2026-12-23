# Running `apoptosis-eval` on Databricks

[`apoptosis_release_gate.py`](apoptosis_release_gate.py) is a Databricks notebook-format script (`# Databricks notebook source`) that runs the release gate directly on a Spark / Unity Catalog table.

## Runtime Compatibility

| Databricks Runtime | Shipped Libraries | Status |
|---|---|---|
| **17.3 LTS** *(recommended)* | Python 3.12, `pandas 2.2.3`, `numpy 2.1.3`, `scipy 1.15.1` | Installs cleanly from PyPI |
| **16.4 LTS** | Python 3.12.3, `pandas 1.5.3`, `numpy 1.26.4`, `scipy 1.13.1` | Installs cleanly (`pandas>=1.5.0`) without upgrading `pandas` |

The bootstrap runs on the driver only (~0.2 GB RAM / ~40 s for 1M rows), so no worker nodes are required.

## Air-Gapped / Restricted Workspaces

If PyPI access is blocked in your Databricks workspace, upload the wheel from GitHub Releases to a Unity Catalog Volume and install it directly:

```python
%pip install /Volumes/<catalog>/<schema>/<volume>/apoptosis_eval-0.2.1-py3-none-any.whl
dbutils.library.restartPython()
```
