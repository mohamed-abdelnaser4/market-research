import os

from .graph import build_graph


def main() -> None:
    from langchain_azure_ai.agents.hosting import ResponsesHostServer

    graph = build_graph()
    ResponsesHostServer(graph).run(port=int(os.environ.get("PORT", "8088")))


if __name__ == "__main__":
    main()
