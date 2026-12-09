"""Optional adapters for other libraries. Each one lives in its own module and imports its library
only when that module is imported, so `import privacy_gateway.integrations` pulls in nothing extra.

    privacy_gateway.integrations.langchain    protect(runnable, gateway): needs langchain-core
"""

from __future__ import annotations

__all__: list[str] = []
