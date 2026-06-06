from rich.console import Console
from rich.table import Table
from rich.panel import Panel

console = Console()

def task_assignment_model_summary_colored():

    table = Table(title="Task Assignment Model Architecture Summary", show_lines=True)

    table.add_column("Layer (type)", style="cyan", no_wrap=True)
    table.add_column("Output Shape", style="magenta")
    table.add_column("Param #", style="green", justify="right")

    table.add_row("input_layer (TabularInput)", "(None, N_Features)", "0")
    table.add_row("text_vectorizer (OneHotEncoder)", "(None, 500+)", "0")
    table.add_row("train_test_split", "(80% Train / 20% Test)", "0")
    table.add_row("random_forest (Ensemble)", "(None, N_Classes)", "~200 trees")
    table.add_row("prediction_layer (Classifier)", "(None, 1)", "0")

    console.print(table)

    stats = """
[bold yellow]Model Type:[/bold yellow] Random Forest Classifier
[bold cyan]Estimators (Trees):[/bold cyan] 200
[bold green]Trainable Parameters:[/bold green] ~150,000+
[bold red]Non-trainable Parameters:[/bold red] 0

[bold magenta]Input Features:[/bold magenta] One-Hot Encoded Task + Skill
[bold magenta]Output:[/bold magenta] Assigned Employee
    """

    console.print(Panel(stats, title="[bold cyan]Model Parameters Summary[/bold cyan]"))


# Run the summary
task_assignment_model_summary_colored()
