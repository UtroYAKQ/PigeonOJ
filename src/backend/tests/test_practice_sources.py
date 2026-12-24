"""个人练习来源及团队既有引用的回归。"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, text
from app.core.database import SessionLocal
from app.models.contest import Contest, ContestRegistration
from app.models.team import TeamMember
from app.models.user import User, UserRole
from .test_contests import _seed_problem, _contest_payload
from .test_team_endpoints import _org_admin_headers, _create_team, _future_contest_body


async def test_finished_contest_only_private_source(client, admin_headers, user_headers):
    pid = await _seed_problem('赛后私有题')
    contest = await client.post('/api/v1/contests', headers=admin_headers,
        json=_contest_payload(problems=[{'problem_id':pid}],start_offset=-7200,end_offset=3600))
    cid=contest.json()['data']['id']
    root=f'/api/v1/contests/{cid}'
    bookmark=f'/api/v1/problems/{pid}/bookmark'
    entry=f'/api/v1/users/me/problems/{pid}'
    async with SessionLocal() as db:
        uid=await db.scalar(select(User.id).where(User.email=='user@pigeonoj.dev'))
        db.add(ContestRegistration(contest_id=UUID(cid),user_id=uid))
        await db.execute(text("UPDATE problems SET visibility='private' WHERE id=:pid"),{'pid':UUID(pid)})
        await db.commit()
    assert (await client.get(root+'/problems/'+pid,headers=user_headers)).json()['code']==0
    assert (await client.post(bookmark,headers=user_headers)).json()['code']==3001
    async with SessionLocal() as db:
        row=await db.get(Contest,UUID(cid))
        row.end_time=datetime.now(timezone.utc)-timedelta(seconds=1)
        await db.commit()
    assert (await client.post(bookmark,headers=user_headers)).json()['code']==0
    assert (await client.get(entry,headers=user_headers)).json()['code']==0
    query=(await client.get('/api/v1/problems/bookmarks?keyword=赛后私有题',headers=user_headers)).json()['data']
    assert query['total']==1 and not query['items'][0]['locked']
    body={'language':'cpp17','code':'int main(){}'}
    submission=await client.post(entry+'/submissions',headers=user_headers,json=body)
    assert submission.json()['code']==0,submission.text
    sid=submission.json()['data']['submission_id']
    detail=(await client.get('/api/v1/submissions/'+sid,headers=user_headers)).json()['data']
    assert detail['context_type']=='personal' and detail['context_team_id'] is None
    async with SessionLocal() as db:
        reg=await db.scalar(select(ContestRegistration).where(ContestRegistration.contest_id==UUID(cid),ContestRegistration.user_id==uid))
        reg.status='cancelled'
        await db.commit()
    assert (await client.get(entry,headers=user_headers)).json()['code']==3001
    assert (await client.post(entry+'/submissions',headers=user_headers,json=body)).json()['code']==3001
    saved=(await client.get('/api/v1/problems/bookmarks',headers=user_headers)).json()['data']['items'][0]
    assert saved['locked'] and saved['title'] == '赛后私有题'
    assert (await client.get('/api/v1/problems/bookmarks?keyword=赛后私有题',headers=user_headers)).json()['data']['total']==0
    own=(await client.get('/api/v1/submissions/'+sid,headers=user_headers)).json()['data']
    assert own['locked'] and own['code']==body['code'] and own['problem_title'] == '赛后私有题'


async def test_existing_team_ref_keeps_arrangement_when_private(client):
    mentor,org=await _org_admin_headers(client)
    t1=await _create_team(client,mentor,org,'Team One')
    t2=await _create_team(client,mentor,org,'Team Two')
    pid=await _seed_problem('public then private')
    root=f'/api/v1/teams/{t1}'
    assert (await client.post(root+'/problems/references',headers=mentor,json={'problem_id':pid})).json()['code']==0
    async with SessionLocal() as db:
        await db.execute(text("UPDATE problems SET visibility='private' WHERE id=:pid"),{'pid':UUID(pid)})
        await db.commit()
    assert (await client.get(root+'/problems/'+pid,headers=mentor)).json()['code']==0
    assert (await client.post(f'/api/v1/problems/{pid}/bookmark',headers=mentor)).json()['code']==0
    assert (await client.get(f'/api/v1/users/me/problems/{pid}',headers=mentor)).json()['code']==0
    candidate=await client.get(root+'/problems/arrangeable',headers=mentor)
    assert pid in [x['id'] for x in candidate.json()['data']['items']]
    assert (await client.post(f'/api/v1/teams/{t2}/problems/references',headers=mentor,json={'problem_id':pid})).json()['code']!=0
    contest=await client.post(root+'/contests',headers=mentor,json=_future_contest_body(pid))
    assert contest.json()['code']==0,contest.text
    rejected=await client.post(f'/api/v1/teams/{t2}/contests',headers=mentor,json=_future_contest_body(pid))
    assert rejected.json()['code']==1001,rejected.text
    ps=(await client.post(root+'/problem-sets',headers=mentor,json={'title':'队内训练'})).json()['data']['id']
    response=await client.put(root+'/problem-sets/'+ps+'/items',headers=mentor,json={'items':[{'problem_id':pid}]})
    assert response.json()['code']==0,response.text


async def test_team_contest_authority_expires_after_exit(client, user_headers):
    mentor,org=await _org_admin_headers(client)
    tid=await _create_team(client,mentor,org,'Team Contest')
    pid=await _seed_problem('team contest only')
    root=f'/api/v1/teams/{tid}'
    contest=await client.post(root+'/contests',headers=mentor,json=_contest_payload(
        problems=[{'problem_id':pid}],start_offset=-7200,end_offset=-60))
    assert contest.json()['code']==0,contest.text
    cid=contest.json()['data']['id']
    async with SessionLocal() as db:
        uid=await db.scalar(select(User.id).where(User.email=='user@pigeonoj.dev'))
        db.add_all([TeamMember(team_id=UUID(tid),user_id=uid),
                    UserRole(user_id=uid,role_id=UUID('66666666-6666-6666-6666-666666666666'),scope='team',object_id=UUID(tid)),
                    ContestRegistration(contest_id=UUID(cid),user_id=uid)])
        await db.execute(text("UPDATE problems SET visibility='private' WHERE id=:pid"),{'pid':UUID(pid)})
        await db.commit()
    bookmark=f'/api/v1/problems/{pid}/bookmark'
    entry=f'/api/v1/users/me/problems/{pid}'
    assert (await client.get(root+'/contests/'+cid+'/problems/'+pid,headers=user_headers)).json()['code']==0
    assert (await client.post(bookmark,headers=user_headers)).json()['code']==0
    assert (await client.get(entry,headers=user_headers)).json()['code']==0
    assert (await client.post(root+'/exit',headers=user_headers)).json()['code']==0
    assert (await client.get(entry,headers=user_headers)).json()['code']==3001
