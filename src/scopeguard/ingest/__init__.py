"""ScopeGuard ingest package.

Adapters that convert messy real-world input into the internal Pydantic
schemas before validation and analysis. All adapters are deterministic and
incur no LLM cost.
"""

from .contract_loader import load_contract, load_contract_text
from .chat_parser import parse_chat
from .table_loader import load_table, TableResult

__all__ = ["load_contract", "load_contract_text", "parse_chat", "load_table", "TableResult"]
