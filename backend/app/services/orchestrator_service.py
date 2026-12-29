"""Central TIGER Multi-Agent Orchestrator powered by LangGraph."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Literal, TypedDict

from langgraph.graph import END, StateGraph

from app.database import (
    add_control_log,
    create_memory_item,
    get_control_permissions,
    list_memory_items,
    retrieve_relevant_memories,
)
from app.freelance_db import get_deadline_reminders, get_revenue_dashboard
from app.services.control_planner import plan_and_preview
from app.services.control_service import (
    execute_action,
    is_emergency_halted,
    preview_action,
)
from app.services.developer_service import (
    get_git_status_and_diff,
    list_project_files,
)
from app.services.freelance_service import generate_daily_business_report
from app.services.meta_ads_service import (
    generate_client_performance_report,
    get_meta_connection_status,
)
from app.services.voice_service import get_voice_status

AgentName = Literal[
    "computer_control",
    "voice",
    "memory",
    "freelancing",
    "meta_ads",
    "developer",
    "research",
]

CONNECTED_AGENTS: list[AgentName] = [
    "computer_control",
    "voice",
    "memory",
    "freelancing",
    "meta_ads",
    "developer",
    "research",
]

_agent_statuses: dict[str, str] = {agent: "ready" for agent in CONNECTED_AGENTS}
_cancelled_task_ids: set[str] = set()
_task_store: dict[str, dict[str, Any]] = {}


class OrchestratorState(TypedDict):
    task_id: str
    user_prompt: str
    intent: str
    selected_agent: str
    plan: list[str]
    required_permission: str | None
    requires_confirmation: bool
    confirmed: bool
    step_count: int
    max_steps: int
    retries: int
    max_retries: int
    status: str
    result: dict[str, Any]
    verified: bool
    error: str | None
    activity_log: list[dict[str, str]]


def _log_step(
    state: OrchestratorState, node: str, message: str, level: str = "info"
) -> list[dict[str, str]]:
    return [
        *state["activity_log"],
        {
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S"),
            "node": node,
            "level": level,
            "message": message,
        },
    ]


def _check_limits_or_cancelled(state: OrchestratorState) -> str | None:
    if is_emergency_halted():
        return "Emergency Stop is active."
    if state["task_id"] in _cancelled_task_ids:
        return "Task was cancelled by user."
    if state["step_count"] >= state["max_steps"]:
        return f"Execution limit reached ({state['max_steps']} steps)."
    return None


def _understand_intent(state: OrchestratorState) -> dict[str, Any]:
    blocker = _check_limits_or_cancelled(state)
    if blocker:
        return {
            "status": "cancelled" if "cancelled" in blocker.lower() else "failed",
            "error": blocker,
            "activity_log": _log_step(state, "understand_intent", blocker, "warn"),
        }

    prompt = state["user_prompt"].strip()
    return {
        "intent": prompt,
        "step_count": state["step_count"] + 1,
        "activity_log": _log_step(
            state, "understand_intent", f"Parsed intent: '{prompt[:80]}'"
        ),
    }


def _select_agent(state: OrchestratorState) -> dict[str, Any]:
    if state["status"] in {"cancelled", "failed"}:
        return {}

    lower = state["intent"].lower()
    agent: AgentName = "research"

    if any(k in lower for k in ("remember", "memory", "preference", "stored")):
        agent = "memory"
    elif any(k in lower for k in ("voice", "whisper", "microphone", "tts", "wakeword")):
        agent = "voice"
    elif any(k in lower for k in ("invoice", "revenue", "freelance", "client", "deadline", "daily report")):
        agent = "freelancing"
    elif any(k in lower for k in ("meta ads", "roas", "cpc", "cpm", "ctr", "ad account")):
        agent = "meta_ads"
    elif any(k in lower for k in ("git", "diff", "code", "vercel", "developer", "vscode", "antigravity")):
        agent = "developer"
    elif any(k in lower for k in ("open ", "calculator", "notepad", "whatsapp", "screenshot", "folder", "type ", "terminal")):
        agent = "computer_control"
    else:
        agent = "research"

    _agent_statuses[agent] = "active"
    return {
        "selected_agent": agent,
        "step_count": state["step_count"] + 1,
        "activity_log": _log_step(
            state, "select_agent", f"Selected '{agent}' agent."
        ),
    }


def _create_plan(state: OrchestratorState) -> dict[str, Any]:
    if state["status"] in {"cancelled", "failed"}:
        return {}

    agent = state["selected_agent"]
    lower = state["intent"].lower()
    required_perm: str | None = None
    requires_confirm = False

    if agent == "computer_control":
        if "screenshot" in lower:
            required_perm = "allow_screenshots"
            requires_confirm = True
        elif "type " in lower or "mouse" in lower or "keyboard" in lower:
            required_perm = "allow_input"
            requires_confirm = True
        elif "terminal" in lower or "git status" in lower:
            required_perm = "allow_terminal"
            requires_confirm = True
        else:
            required_perm = "allow_apps"
    elif agent == "meta_ads" and any(k in lower for k in ("publish", "budget", "pause")):
        requires_confirm = True

    plan = [
        f"Route request to {agent} agent",
        "Validate permissions and safety constraints",
        "Execute safe structured operation",
        "Verify result and log execution",
    ]
    return {
        "plan": plan,
        "required_permission": required_perm,
        "requires_confirmation": requires_confirm,
        "step_count": state["step_count"] + 1,
        "activity_log": _log_step(
            state, "create_plan", f"Created {len(plan)}-step plan."
        ),
    }


def _check_permissions(state: OrchestratorState) -> dict[str, Any]:
    if state["status"] in {"cancelled", "failed"}:
        return {}

    blocker = _check_limits_or_cancelled(state)
    if blocker:
        return {
            "status": "cancelled" if "cancelled" in blocker.lower() else "failed",
            "error": blocker,
            "activity_log": _log_step(state, "check_permissions", blocker, "warn"),
        }

    perm_key = state["required_permission"]
    if perm_key:
        perms = get_control_permissions()
        if not perms.get(perm_key, False):
            _agent_statuses[state["selected_agent"]] = "ready"
            return {
                "status": "awaiting_permission",
                "error": f"Permission '{perm_key}' is disabled. Enable it to proceed.",
                "activity_log": _log_step(
                    state,
                    "check_permissions",
                    f"Paused: permission '{perm_key}' required.",
                    "warn",
                ),
            }

    if state["requires_confirmation"] and not state["confirmed"]:
        _agent_statuses[state["selected_agent"]] = "ready"
        return {
            "status": "awaiting_confirmation",
            "error": "Explicit user confirmation required before executing this action.",
            "activity_log": _log_step(
                state,
                "check_permissions",
                "Paused: awaiting explicit user confirmation.",
                "warn",
            ),
        }

    return {
        "step_count": state["step_count"] + 1,
        "activity_log": _log_step(
            state, "check_permissions", "Permissions and safety checks passed."
        ),
    }


def _execute_task(state: OrchestratorState) -> dict[str, Any]:
    blocker = _check_limits_or_cancelled(state)
    if blocker:
        _agent_statuses[state["selected_agent"]] = "ready"
        return {
            "status": "cancelled" if "cancelled" in blocker.lower() else "failed",
            "error": blocker,
            "activity_log": _log_step(state, "execute_task", blocker, "warn"),
        }

    agent = state["selected_agent"]
    intent = state["intent"]
    lower = intent.lower()

    try:
        output: dict[str, Any]
        if agent == "memory":
            if "save" in lower or "remember that" in lower:
                item = create_memory_item(
                    category="preference",
                    title="Orchestrator Note",
                    content=intent,
                    tags="orchestrator",
                )
                output = {"saved_memory": item}
            else:
                memories = retrieve_relevant_memories(intent, limit=6)
                output = {"memories": memories, "total_stored": len(list_memory_items())}
        elif agent == "voice":
            output = get_voice_status()
        elif agent == "freelancing":
            if "deadline" in lower:
                output = {"deadlines": get_deadline_reminders(14)}
            elif "report" in lower:
                output = generate_daily_business_report()
            else:
                output = get_revenue_dashboard()
        elif agent == "meta_ads":
            if "report" in lower or "roas" in lower or "cpc" in lower:
                output = generate_client_performance_report("act_demo_1001")
            else:
                output = get_meta_connection_status()
        elif agent == "developer":
            if "git" in lower or "diff" in lower:
                output = get_git_status_and_diff()
            else:
                output = list_project_files(".")
        elif agent == "computer_control":
            preview = plan_and_preview(intent)
            if preview["requires_confirmation"] and not state["confirmed"]:
                output = {"preview": preview}
            else:
                output = execute_action(preview["action_id"], confirmed=state["confirmed"])
        else:
            # research agent (safe read-only workspace + system info)
            prev = preview_action("read_system_info", {})
            sys_info = execute_action(prev["action_id"], confirmed=True)
            files = list_project_files(".")
            output = {
                "system_info": sys_info["result"],
                "workspace_files_count": len(files["entries"]),
            }

        return {
            "result": output,
            "status": "executed",
            "step_count": state["step_count"] + 1,
            "activity_log": _log_step(
                state, "execute_task", f"Agent '{agent}' executed successfully."
            ),
        }
    except Exception as exc:
        next_retry = state["retries"] + 1
        if next_retry <= state["max_retries"] and state["step_count"] + 1 < state["max_steps"]:
            return {
                "retries": next_retry,
                "status": "retry",
                "step_count": state["step_count"] + 1,
                "error": str(exc),
                "activity_log": _log_step(
                    state,
                    "execute_task",
                    f"Error encountered ({exc}); recovering (retry {next_retry}/{state['max_retries']}).",
                    "warn",
                ),
            }
        _agent_statuses[agent] = "error"
        return {
            "status": "failed",
            "error": str(exc),
            "activity_log": _log_step(
                state, "execute_task", f"Execution failed: {exc}", "error"
            ),
        }


def _verify_result(state: OrchestratorState) -> dict[str, Any]:
    agent = state["selected_agent"]
    _agent_statuses[agent] = "ready"
    verified = bool(state["result"]) and state["status"] == "executed"

    add_control_log(
        action_id=state["task_id"],
        tool_name=f"orchestrator:{agent}",
        arguments={"prompt": state["intent"]},
        risk_level="safe",
        status="executed" if verified else "error",
        result_summary=f"LangGraph run verified={verified} in {state['step_count']} steps.",
    )

    return {
        "verified": verified,
        "status": "completed" if verified else "failed",
        "step_count": state["step_count"] + 1,
        "activity_log": _log_step(
            state,
            "verify_result",
            f"Verification {'passed' if verified else 'failed'}.",
        ),
    }


def _route_after_permissions(state: OrchestratorState) -> str:
    if state["status"] in {"awaiting_permission", "awaiting_confirmation", "cancelled", "failed"}:
        return END
    return "execute_task"


def _route_after_execute(state: OrchestratorState) -> str:
    if state["status"] == "retry":
        return "execute_task"
    if state["status"] in {"cancelled", "failed"}:
        return END
    return "verify_result"


def _build_graph():
    graph = StateGraph(OrchestratorState)
    graph.add_node("understand_intent", _understand_intent)
    graph.add_node("select_agent", _select_agent)
    graph.add_node("create_plan", _create_plan)
    graph.add_node("check_permissions", _check_permissions)
    graph.add_node("execute_task", _execute_task)
    graph.add_node("verify_result", _verify_result)

    graph.set_entry_point("understand_intent")
    graph.add_edge("understand_intent", "select_agent")
    graph.add_edge("select_agent", "create_plan")
    graph.add_edge("create_plan", "check_permissions")
    graph.add_conditional_edges(
        "check_permissions",
        _route_after_permissions,
        {END: END, "execute_task": "execute_task"},
    )
    graph.add_conditional_edges(
        "execute_task",
        _route_after_execute,
        {"execute_task": "execute_task", "verify_result": "verify_result", END: END},
    )
    graph.add_edge("verify_result", END)
    return graph.compile()


_compiled_graph = _build_graph()


def run_orchestrator_task(
    prompt: str,
    confirmed: bool = False,
    max_steps: int = 6,
) -> dict[str, Any]:
    """Execute a multi-agent workflow via the LangGraph StateGraph."""
    task_id = f"orch-{uuid.uuid4().hex[:10]}"
    clamped_max = max(2, min(10, max_steps))

    initial_state: OrchestratorState = {
        "task_id": task_id,
        "user_prompt": prompt,
        "intent": "",
        "selected_agent": "",
        "plan": [],
        "required_permission": None,
        "requires_confirmation": False,
        "confirmed": confirmed,
        "step_count": 0,
        "max_steps": clamped_max,
        "retries": 0,
        "max_retries": 1,
        "status": "running",
        "result": {},
        "verified": False,
        "error": None,
        "activity_log": [],
    }

    final_state = dict(_compiled_graph.invoke(initial_state))
    _task_store[task_id] = final_state
    return final_state


def resume_orchestrator_task(task_id: str, confirmed: bool = True) -> dict[str, Any]:
    """Resume a paused orchestrator task after granting permission or confirmation."""
    existing = _task_store.get(task_id)
    if not existing:
        raise ValueError("Orchestrator task not found.")
    return run_orchestrator_task(
        prompt=existing["user_prompt"],
        confirmed=confirmed,
        max_steps=existing["max_steps"],
    )


def cancel_orchestrator_task(task_id: str) -> dict[str, Any]:
    """Cancel an orchestrator task."""
    _cancelled_task_ids.add(task_id)
    if task_id in _task_store:
        _task_store[task_id]["status"] = "cancelled"
        _task_store[task_id]["error"] = "Cancelled by user."
    return {"task_id": task_id, "status": "cancelled"}


def get_orchestrator_status() -> dict[str, Any]:
    """Return live status of all 7 connected agents and recent orchestrator tasks."""
    recent_tasks = list(_task_store.values())[-10:][::-1]
    return {
        "engine": "langgraph",
        "agents": dict(_agent_statuses),
        "connected_agents": list(CONNECTED_AGENTS),
        "recent_tasks": recent_tasks,
    }
