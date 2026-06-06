from rich.console import Console
from rich.table import Table
from rich.panel import Panel

console = Console()

def resume_parser_model_summary_colored():

    table = Table(title="Resume Parser Model Architecture Summary", show_lines=True)

    table.add_column("Layer (type)", style="cyan", no_wrap=True)
    table.add_column("Output Shape", style="magenta")
    table.add_column("Param #", style="green", justify="right")

    table.add_row("input_layer (PDFInputLayer)", "(None, RAW_TEXT)", "0")
    table.add_row("text_extraction (PyPDF)", "(None, RAW_TEXT)", "0")
    table.add_row("text_preprocessing (RegexCleaner)", "(None, CLEAN_TEXT)", "0")
    table.add_row("name_extraction (RuleBased)", "(None, 1)", "0")
    table.add_row("email_extraction (RegexLayer)", "(None, 1)", "0")
    table.add_row("mobile_extraction (RegexLayer)", "(None, 1)", "0")
    table.add_row("experience_extraction (DateParser)", "(None, 1)", "0")
    table.add_row("skill_ner_model (spaCy NER)", "(None, N_SKILLS)", "~12,500")
    table.add_row("output_layer (ParserOutput)", "(None, 7 Fields)", "0")

    console.print(table)

    stats = """
[bold yellow]Total params:[/bold yellow] ~12,500
[bold green]Trainable params:[/bold green] ~12,500
[bold red]Non-trainable params:[/bold red] 0
    """

    console.print(Panel(stats, title="[bold cyan]Model Parameters Summary[/bold cyan]"))


# Run the summary
resume_parser_model_summary_colored()
