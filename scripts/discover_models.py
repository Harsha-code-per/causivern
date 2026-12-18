"""List authenticated model metadata without making inference requests."""

import asyncio
import json
import os

from causivern_agent.model_catalog import CatalogError, discover_models
from causivern_agent.model_config import DEFAULT_KEYS


async def main() -> None:
    async def discover(provider, env):
        key = os.getenv(env)
        if not key:
            return provider.value, {"error": "credential unavailable"}
        try:
            models = await discover_models(provider, key)
            return provider.value, {
                "count": len(models),
                "models": [model.model_dump(mode="json") for model in models],
            }
        except CatalogError as exc:
            return provider.value, {"error": str(exc)}

    print(
        json.dumps(
            dict(
                await asyncio.gather(
                    *(discover(provider, env) for provider, env in DEFAULT_KEYS.items())
                )
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
