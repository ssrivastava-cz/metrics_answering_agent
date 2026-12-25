
class OpenAIModel:
    """Pricing for OpenAI models, in USD per 1M tokens."""

    PRICING = {
        "gpt-6-luna":   {"input": 0.10, "output": 0.50},
        "gpt-5.6-luna": {"input": 0.20, "output": 1.20},
        "gpt-5.4-mini": {"input": 0.75, "output": 4.50},
        "gpt-5.4-nano": {"input": 0.20, "output": 1.25},
        "gpt-5-mini":   {"input": 0.25, "output": 2.00},
        "gpt-5-nano":   {"input": 0.05, "output": 0.40},
    }

    def __init__(self, name: str):
        if name not in self.PRICING:
            raise ValueError(f"Unknown model '{name}'. Choose from: {', '.join(self.PRICING)}")
        self.name = name
        self.input_cost = self.PRICING[name]["input"]
        self.output_cost = self.PRICING[name]["output"]

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        """Return the USD cost for the given token counts."""
        return (input_tokens * self.input_cost + output_tokens * self.output_cost) / 1_000_000

    def __repr__(self) -> str:
        return f"Model(name={self.name!r}, input=${self.input_cost}/1M, output=${self.output_cost}/1M)"

