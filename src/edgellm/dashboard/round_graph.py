from edgellm.core.planner import fingerprint


def project_graph(branches, shared):
    nodes, edges = {}, []

    def node(key, kind, **data):
        nodes[key] = {"id": key, "kind": kind, **data}
        return key

    def edge(source, target, relation, ref, changes=None):
        if source not in nodes or target not in nodes:
            return
        item = {"from": source, "to": target, "relation": relation, "source": ref, "changes": changes}
        edges.append({"id": f"edge:{len(edges)}", **item})

    def cid(branch, candidate):
        return f"candidate:{'shared' if candidate in shared else branch}:{candidate}"

    for branch, data in branches.items():
        for candidate, row in data["candidates"].items():
            key = cid(branch, candidate)
            if key not in nodes:
                node(key, "candidate", branch="shared" if candidate in shared else branch,
                     candidate=candidate, round=row["round"], state=row["status"], source=row["source"])
        for number, row in sorted(data["rounds"].items()):
            round_key = f"round:{branch}:{number}"
            node(round_key, "round", branch=branch, round=number, source=row["source"], state=row["state"])
            if number:
                node(f"decision:{branch}:{number}", "decision", branch=branch, round=number, source=row["source"])
            decision = row.get("decision") or {}
            for i, event in enumerate(decision.get("proposal_events", [])):
                node(f"proposal:{branch}:{number}:{i}", "proposal", branch=branch, round=number,
                     state="accepted" if event.get("accepted") else "rejected", source=row["source"], event=event)
        final = data["final"]
        stop = data.get("stop", {}).get("stop_reason")
        last_round = max(data["rounds"], default=0)
        if stop:
            node(f"stop:{branch}", "stop", branch=branch, round=last_round,
                 source=data["stop_source"], state=stop)
        if final.get("confirmation_run_ids"):
            node(f"confirmation:{branch}", "confirmation", branch=branch, round=last_round,
                 source=data["final_source"], state=final["status"])
    for branch, data in branches.items():
        previous = None
        previous_number = None
        candidates = data["candidates"]

        def diff(parent, child):
            if parent not in candidates or child not in candidates:
                return None
            a, b = (candidates[key]["parameters"] for key in (parent, child))
            return {key: [a.get(key), value] for key, value in b.items() if a.get(key) != value}

        for number, row in sorted(data["rounds"].items()):
            round_key = f"round:{branch}:{number}"
            decision_key = f"decision:{branch}:{number}"
            edge(previous, round_key, "round_next", row["source"])
            decision = row.get("decision") or {}
            feedbacks = [request.get("feedback", {}) for request in decision.get("requests", [])]
            if not feedbacks:
                feedbacks = [decision.get("feedback", {})]
            supplied = {item.get("candidate_id") for feedback in feedbacks
                        for item in feedback.get("measured_candidates", [])}
            if any(candidate in supplied and record["round"] == previous_number
                   for candidate, record in candidates.items()):
                edge(previous, decision_key, "feedback_input", row["source"])
            previous_number = number
            previous = round_key
            edge(round_key, cid(branch, row.get("incumbent")), "incumbent_reference", row["incumbent_source"])
            anchors = {f"c-{fingerprint(item['parameters'])}" for item in decision.get("advisor_anchors", [])}
            for i, event in enumerate(decision.get("proposal_events", [])):
                proposal = f"proposal:{branch}:{number}:{i}"
                parent = event.get("parent_candidate_id", event.get("parent"))
                child = event.get("candidate_id")
                edge(decision_key, proposal, "proposal_output", row["source"])
                edge(cid(branch, parent), proposal, "proposed_from", row["source"], diff(parent, child))
                if event.get("accepted"):
                    edge(proposal, cid(branch, child), "materialized_as", row["source"])
                elif event.get("reason") in {"already_measured", "duplicate", "duplicate_proposal"}:
                    edge(proposal, cid(branch, child), "duplicate_of", row["source"])
            for proposal in decision.get("proposals", []):
                child = f"c-{fingerprint(proposal['parameters'])}"
                parent = proposal.get("parent_candidate_id")
                if child not in anchors and parent in anchors:
                    edge(cid(branch, parent), cid(branch, child), "expanded_from", row["source"], diff(parent, child))
                elif child not in anchors:
                    edge(cid(branch, parent), cid(branch, child), "proposed_from", row["source"], diff(parent, child))
        edge(previous, f"stop:{branch}", "stopped_after", data.get("stop_source"))
        edge(cid(branch, data["final"].get("selected_candidate_id")), f"confirmation:{branch}",
             "confirmed_as", data["final_source"])
    return {"schema_version": 1, "nodes": nodes, "edges": edges}
