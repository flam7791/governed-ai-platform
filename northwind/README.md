# Northwind: one company through six tools

Northwind Group is a fictional bank and insurer with eight AI use cases. The story asks one
question: **which of them should the board stop?** [See the answer](https://flam7791.github.io/governed-ai-platform/).

| File | What it is |
|---|---|
| [company.json](company.json) | The only description of the group: its uses, costs, owners and measurements |
| [policies.json](policies.json) | Its AI policies and controls |
| [run_case.py](run_case.py) | Runs the six tools in order; each one uses what the others produced |
| [tools.env](tools.env) | The tool versions the story is run with |
| [chapters.json](chapters.json) | The order of the story, shared by every demo page |
| [results/board.md](results/board.md) | The page the board reads |

Run it with the seven repositories side by side:

```bash
pip install ../governed-llm-gateway
python northwind/run_case.py --repos ..
```

`--export` refreshes the `examples/northwind` folder in each tool's repository, and
`--check-examples` fails if one of them is out of date or if two tools contradict each other.
