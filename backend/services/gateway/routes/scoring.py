"""
Scoring endpoints.
Especificacion v2: submitAllScore, submitOneScore, updateScore,
getCategoria.
"""
import logging
import grpc
from fastapi import APIRouter, HTTPException, Query

log = logging.getLogger("gateway.routes.scoring")
router = APIRouter()


@router.post("/scores")
async def store_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
    role: str = Query(...),
    value: float = Query(...),
):
    import scoring_pb2
    from grpc_clients import scoring_stub

    try:
        stub, channel = scoring_stub()
        resp = stub.StoreScore(
            scoring_pb2.StoreScoreRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
                role=role,
                puntaje=value,
            ),
            timeout=5,
        )
        channel.close()
        return {"ok": resp.ok}
    except grpc.RpcError as e:
        log.error("store_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("store_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@router.post("/scores/submit-all")
async def submit_all_score(
    championship: str = Query(...),
    category: str = Query(...),
    judge_rut: str = Query(...),
    db: float = Query(...),
    da: float = Query(...),
    a1: float = Query(default=0),
    a2: float = Query(default=0),
    a3: float = Query(default=0),
    a4: float = Query(default=0),
    e1: float = Query(default=0),
    e2: float = Query(default=0),
    e3: float = Query(default=0),
    e4: float = Query(default=0),
    banca: int = Query(...),
    desc: float = Query(default=0.0),
):
    import scoring_pb2
    from grpc_clients import scoring_stub
    from validators import validate_judge_banca, get_active_gymnast, BackendUnavailableError

    try:
        validation = await validate_judge_banca(judge_rut, championship, banca)
    except BackendUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e))

    if not validation["valid"]:
        raise HTTPException(status_code=403, detail=validation["error"])

    active = await get_active_gymnast(championship, category)
    if not active or not active.get("gymnast_rut"):
        raise HTTPException(status_code=400, detail="No hay gimnasta activa en esta categoria")

    gymnast_rut = active["gymnast_rut"]

    a_values = [v for v in [a1, a2, a3, a4] if v != 0]
    e_values = [v for v in [e1, e2, e3, e4] if v != 0]

    try:
        stub, channel = scoring_stub()

        stub.StoreScore(scoring_pb2.StoreScoreRequest(
            championship=championship, category=category,
            gymnast_rut=gymnast_rut, role="db", puntaje=db,
        ), timeout=5)

        stub.StoreScore(scoring_pb2.StoreScoreRequest(
            championship=championship, category=category,
            gymnast_rut=gymnast_rut, role="da", puntaje=da,
        ), timeout=5)

        for a_val in a_values:
            stub.StoreScore(scoring_pb2.StoreScoreRequest(
                championship=championship, category=category,
                gymnast_rut=gymnast_rut, role="a", puntaje=a_val,
            ), timeout=5)

        for e_val in e_values:
            stub.StoreScore(scoring_pb2.StoreScoreRequest(
                championship=championship, category=category,
                gymnast_rut=gymnast_rut, role="e", puntaje=e_val,
            ), timeout=5)

        if desc != 0:
            stub.StoreScore(scoring_pb2.StoreScoreRequest(
                championship=championship, category=category,
                gymnast_rut=gymnast_rut, role="desc", puntaje=desc,
            ), timeout=5)

        display = stub.GetGymnastDisplay(
            scoring_pb2.GetGymnastDisplayRequest(
                championship=championship, category=category,
            ),
            timeout=5,
        )
        channel.close()

        return {
            "ok": True,
            "total": display.total,
            "gymnast_rut": gymnast_rut,
        }
    except grpc.RpcError as e:
        log.error("submit_all_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("submit_all_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@router.post("/scores/submit-one")
async def submit_one_score(
    championship: str = Query(...),
    category: str = Query(...),
    judge_rut: str = Query(...),
    rol: str = Query(...),
    puntaje: float = Query(...),
    banca: int = Query(...),
):
    import scoring_pb2
    from grpc_clients import scoring_stub
    from validators import validate_judge_banca, get_active_gymnast, BackendUnavailableError

    try:
        validation = await validate_judge_banca(judge_rut, championship, banca)
    except BackendUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e))
    if not validation["valid"]:
        raise HTTPException(status_code=403, detail=validation["error"])

    active = await get_active_gymnast(championship, category)
    if not active or not active.get("gymnast_rut"):
        raise HTTPException(status_code=400, detail="No hay gimnasta activa en esta categoria")

    gymnast_rut = active["gymnast_rut"]

    try:
        stub, channel = scoring_stub()
        resp = stub.StoreScore(
            scoring_pb2.StoreScoreRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
                role=rol,
                puntaje=puntaje,
            ),
            timeout=5,
        )

        display = stub.GetGymnastDisplay(
            scoring_pb2.GetGymnastDisplayRequest(
                championship=championship, category=category,
            ),
            timeout=5,
        )
        channel.close()

        return {
            "ok": resp.ok,
            "totalParcial": display.total,
            "gymnast_rut": gymnast_rut,
        }
    except grpc.RpcError as e:
        log.error("submit_one_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("submit_one_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@router.post("/scores/update")
async def update_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
    rol: str = Query(...),
    puntaje: float = Query(...),
):
    import scoring_pb2
    from grpc_clients import scoring_stub

    try:
        stub, channel = scoring_stub()
        resp = stub.UpdateScore(
            scoring_pb2.UpdateScoreRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
                role=rol,
                index=0,
                puntaje=puntaje,
            ),
            timeout=5,
        )

        display = stub.GetGymnastDisplay(
            scoring_pb2.GetGymnastDisplayRequest(
                championship=championship, category=category,
            ),
            timeout=5,
        )
        channel.close()

        return {
            "ok": resp.ok,
            "total": display.total,
        }
    except grpc.RpcError as e:
        log.error("update_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("update_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@router.get("/scores/category")
async def get_categoria(
    championship: str = Query(...), category: str = Query(...)
):
    import scoring_pb2
    import roster_pb2
    from grpc_clients import scoring_stub, roster_stub

    try:
        stub_s, ch_s = scoring_stub()
        resp = stub_s.GetFinalResults(
            scoring_pb2.GetFinalResultsRequest(
                championship=championship, category=category
            ),
            timeout=5,
        )

        stub_r, ch_r = roster_stub()
        gym_resp = stub_r.GetGymnastsByCategory(
            roster_pb2.GetGymnastsByCategoryRequest(
                championship_id=championship, category=category
            ),
            timeout=5,
        )
        ch_s.close()
        ch_r.close()

        gym_map = {g.gymnast_rut: (g.gymnast_name, g.club) for g in gym_resp.gymnasts}

        return {
            "championship": championship,
            "category": category,
            "gymnasts": [
                {
                    "gymnastRut": s.gymnast_rut,
                    "name": gym_map.get(s.gymnast_rut, ("", ""))[0],
                    "club": gym_map.get(s.gymnast_rut, ("", ""))[1],
                    "db": s.db,
                    "da": s.da,
                    "a": list(s.a),
                    "e": list(s.e),
                    "desc": s.desc,
                    "total": s.total,
                }
                for s in resp.gymnasts
            ],
        }
    except grpc.RpcError as e:
        log.error("get_categoria failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("get_categoria failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@router.get("/scores/public")
async def get_public_results(
    championship: str = Query(...), category: str = Query(...)
):
    import scoring_pb2
    import roster_pb2
    from grpc_clients import scoring_stub, roster_stub

    try:
        stub_s, ch_s = scoring_stub()
        resp = stub_s.GetPublicResults(
            scoring_pb2.GetPublicResultsRequest(
                championship=championship, category=category
            ),
            timeout=5,
        )
        ch_s.close()

        # Fetch names from roster
        name_map = {}
        try:
            stub_r, ch_r = roster_stub()
            gym_resp = stub_r.GetGymnastsByCategory(
                roster_pb2.GetGymnastsByCategoryRequest(
                    championship_id=championship, category=category
                ),
                timeout=5,
            )
            ch_r.close()
            for g in gym_resp.gymnasts:
                name_map[g.gymnast_rut] = (g.gymnast_name, g.club, g.order)
        except Exception:
            pass

        return {
            "championship": championship,
            "category": category,
            "scores": [
                {
                    "gymnast_rut": s.gymnast_rut,
                    "name": name_map.get(s.gymnast_rut, ("", "", 0))[0],
                    "club": name_map.get(s.gymnast_rut, ("", "", 0))[1],
                    "order": name_map.get(s.gymnast_rut, ("", "", 0))[2],
                    "db": s.db,
                    "da": s.da,
                    "descuento": s.desc,
                    "total": s.total,
                }
                for s in resp.gymnasts
            ],
        }
    except grpc.RpcError as e:
        log.error("get_public_results failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("get_public_results failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
