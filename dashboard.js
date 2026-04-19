const backendBaseUrl =
  window.location.port === "8000"
    ? ""
    : `${window.location.protocol}//${window.location.hostname || "127.0.0.1"}:8000`;

const totalUsersEl = document.getElementById("totalUsers");
const activeChatsEl = document.getElementById("activeChats");
const openTicketsEl = document.getElementById("openTickets");
const satisfactionScoreEl = document.getElementById("satisfactionScore");
const ticketListEl = document.getElementById("ticketList");
const refreshBtn = document.getElementById("refreshBtn");
const newTicketBtn = document.getElementById("newTicketBtn");

async function fetchMetrics() {
  try {
    const response = await fetch(`${backendBaseUrl}/api/dashboard`);
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Unable to load metrics");
    }

    totalUsersEl.textContent = data.total_users;
    activeChatsEl.textContent = data.active_chats;
    openTicketsEl.textContent = data.open_tickets;
    satisfactionScoreEl.textContent = `${data.satisfaction_score}%`;
  } catch (error) {
    console.error(error);
  }
}

async function fetchTickets() {
  try {
    const response = await fetch(`${backendBaseUrl}/api/tickets`);
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Unable to load tickets");
    }

    ticketListEl.innerHTML = data.map(buildTicketRow).join("");
  } catch (error) {
    console.error(error);
    ticketListEl.innerHTML = `<tr><td colspan="7" style="color: #ef4444;">${error.message}</td></tr>`;
  }
}

function buildTicketRow(ticket) {
  const statusClass = ticket.status.replace(/\s+/g, "_").toLowerCase();
  const priorityClass = ticket.priority.replace(/\s+/g, "_").toLowerCase();
  return `
    <tr>
      <td>#${ticket.id}</td>
      <td>${ticket.user_id}</td>
      <td>${ticket.title}</td>
      <td><span class="badge ${statusClass}">${ticket.status}</span></td>
      <td><span class="badge ${priorityClass}">${ticket.priority}</span></td>
      <td>${new Date(ticket.updated_at).toLocaleString()}</td>
      <td>
        <button class="action-button" onclick="updateTicketStatus(${ticket.id}, 'in_progress')">In Progress</button>
        <button class="action-button" onclick="updateTicketStatus(${ticket.id}, 'resolved')">Resolve</button>
      </td>
    </tr>
  `;
}

async function updateTicketStatus(ticketId, status) {
  try {
    const response = await fetch(`${backendBaseUrl}/api/tickets/${ticketId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.detail || "Unable to update ticket");
    }
    fetchMetrics();
    fetchTickets();
  } catch (error) {
    console.error(error);
    alert(`Ticket update failed: ${error.message}`);
  }
}

window.addEventListener("load", () => {
  fetchMetrics();
  fetchTickets();
});

refreshBtn.addEventListener("click", () => {
  fetchMetrics();
  fetchTickets();
});

newTicketBtn.addEventListener("click", () => {
  window.location.href = "/chat";
});
