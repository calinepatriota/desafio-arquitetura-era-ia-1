"""Mede acoplamento (Ca, Ce, I, A, D) dos módulos de um pacote Python.

Uso:
    python metrics/coupling.py <caminho/para/app/helpdesk> <nome>

Grava metrics/results/<nome>.csv (component,ca,ce,i,a,d) e metrics/results/<nome>.png
(gráfico A x I com a Main Sequence).

Régua (requisito 3 do desafio):
- componente: cada módulo .py do pacote, inclusive em subpastas, exceto __init__.py,
  identificado pelo caminho com pontos relativo ao pacote (ex.: adapters.gateway);
- dependência: import relativo ou absoluto que resolve para outro componente;
  bibliotecas externas e da biblioteca padrão não contam;
- Ca: quantos componentes importam este; Ce: quantos este importa;
- I = Ce / (Ce + Ca), ou 0 quando ambos são 0;
- A = classes abstratas (herdam de typing.Protocol ou abc.ABC) / total de classes, ou 0 sem classes;
- D = |A + I - 1|; tudo arredondado para 2 casas.
"""

import ast
import csv
import sys
from pathlib import Path

ABSTRACT_BASES = {"Protocol", "ABC", "typing.Protocol", "abc.ABC", "typing_extensions.Protocol"}


def discover(root: Path) -> dict[str, Path]:
    components = {}
    for path in sorted(root.rglob("*.py")):
        if path.name == "__init__.py":
            continue
        rel = path.relative_to(root).with_suffix("")
        components[".".join(rel.parts)] = path
    return components


def resolve_candidates(node, component: str, root_name: str) -> list[list[str]]:
    """Para cada import, devolve listas de caminhos (relativos à raiz) candidatos.

    Cada item da lista externa é um alvo; os candidatos de um alvo são tentados em ordem
    (o mais específico primeiro).
    """
    targets = []
    pkg = component.split(".")[:-1]
    if isinstance(node, ast.Import):
        for alias in node.names:
            parts = alias.name.split(".")
            if parts[0] != root_name:
                continue
            targets.append([".".join(parts[1:])])
    elif isinstance(node, ast.ImportFrom):
        if node.level:
            up = node.level - 1
            if up > len(pkg):
                return []
            base = pkg[: len(pkg) - up] if up else list(pkg)
            if node.module:
                base = base + node.module.split(".")
        else:
            if not node.module:
                return []
            parts = node.module.split(".")
            if parts[0] != root_name:
                return []
            base = parts[1:]
        for alias in node.names:
            targets.append([".".join(base + [alias.name]), ".".join(base)])
    return targets


def base_name(expr) -> str:
    if isinstance(expr, ast.Subscript):
        expr = expr.value
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        prefix = base_name(expr.value)
        return f"{prefix}.{expr.attr}" if prefix else expr.attr
    return ""


def measure(root: Path) -> list[dict]:
    root = root.resolve()
    root_name = root.name
    components = discover(root)
    efferent: dict[str, set[str]] = {c: set() for c in components}
    abstractness: dict[str, float] = {}

    for comp, path in components.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        classes = abstract = 0
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for candidates in resolve_candidates(node, comp, root_name):
                    for cand in candidates:
                        if cand in components:
                            if cand != comp:
                                efferent[comp].add(cand)
                            break
            elif isinstance(node, ast.ClassDef):
                classes += 1
                if any(base_name(b) in ABSTRACT_BASES for b in node.bases):
                    abstract += 1
        abstractness[comp] = abstract / classes if classes else 0.0

    afferent = {c: 0 for c in components}
    for comp, deps in efferent.items():
        for dep in deps:
            afferent[dep] += 1

    rows = []
    for comp in components:
        ca, ce = afferent[comp], len(efferent[comp])
        i = ce / (ce + ca) if (ce + ca) else 0.0
        a = abstractness[comp]
        d = abs(a + i - 1)
        rows.append({"component": comp, "ca": ca, "ce": ce,
                     "i": round(i, 2), "a": round(a, 2), "d": round(d, 2)})
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["component", "ca", "ce", "i", "a", "d"])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: (f"{v:.2f}" if isinstance(v, float) else v) for k, v in row.items()})


def plot(rows: list[dict], name: str, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 7))
    ax.plot([0, 1], [1, 0], color="#555", linestyle="--", label="Main Sequence (A + I = 1)")
    ax.fill([0, 0.5, 0], [0, 0, 0.5], color="#d62728", alpha=0.08, label="Zona de dor")
    ax.fill([1, 0.5, 1], [1, 1, 0.5], color="#1f77b4", alpha=0.08, label="Zona de inutilidade")
    groups: dict[tuple[float, float], list[dict]] = {}
    for row in rows:
        groups.setdefault((row["i"], row["a"]), []).append(row)
    for (i, a), members in groups.items():
        in_pain = a < 0.5 and i < 0.5 and members[0]["d"] >= 0.5
        ax.scatter(i, a, s=60, color="#d62728" if in_pain else "#2a7ab9", zorder=3)
        label = "\n".join(m["component"] for m in members)
        ax.annotate(label, (i, a), textcoords="offset points", xytext=(6, 4), fontsize=8)
    ax.set_xlim(-0.05, 1.1)
    ax.set_ylim(-0.05, 1.1)
    ax.set_xlabel("Instabilidade (I)")
    ax.set_ylabel("Abstração (A)")
    ax.set_title(f"A x I — {name}")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("uso: python metrics/coupling.py <caminho/app/helpdesk> <nome>")
    root, name = Path(sys.argv[1]), sys.argv[2]
    if not root.is_dir():
        sys.exit(f"diretório não encontrado: {root}")
    rows = measure(root)
    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    write_csv(rows, out / f"{name}.csv")
    plot(rows, name, out / f"{name}.png")
    for row in rows:
        print(f"{row['component']:<30} ca={row['ca']} ce={row['ce']} "
              f"i={row['i']:.2f} a={row['a']:.2f} d={row['d']:.2f}")


if __name__ == "__main__":
    main()
