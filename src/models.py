from dataclasses import dataclass

@dataclass
class Ticket:
    key: str
    url: str
    client: str
    client_ticket: str
    date: str
    category: str
    description: str
    actions: str
    assignee: str
    status: str
