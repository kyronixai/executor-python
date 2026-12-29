# kyronix-executor

Official Python Executor SDK for **Kyronix** (`v1.2.0`).

## Install

From PyPI (once published):
```bash
pip install kyronix-executor
```

Or directly from a public GitHub repo:
```bash
pip install "git+https://github.com/kyronixai/executor-python.git"
```

## Quickstart

```python
from kyronix_executor import KyronixExecutor

executor = KyronixExecutor()
executor.register("hello", lambda args: f"Hello, {args.get('name', 'world')}!")
```
