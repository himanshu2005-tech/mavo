"""Opt-in bounded AIRouter dogfood check. Only synthetic Crew data leaves this process.

Reads one named saved route/key; never copies account data or writes the live workspace.
The Core creation proposal is a seeded fixture to avoid spending on unrelated setup.
Agent chat classification and both worker responses use the real saved AIRouter model.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from mavo.config import Settings
from mavo.credentials import DpapiCredentialStore, MemoryCredentialStore
from mavo.crew_composition import dispatch
from mavo.database import Conversation, CoordinatorSession, ModelRoute, TaskRun
from mavo.main import create_app
from mavo.schemas import CoordinatorDecision


class BoundedAIRouter(httpx.AsyncBaseTransport):
    count=0

    async def handle_async_request(self,request):
        if request.url.host!="api.airouter.in" or request.url.path!="/v1/chat/completions":
            raise RuntimeError("Only the AIRouter chat endpoint is allowed in this diagnostic")
        if self.count>=4:
            raise RuntimeError("The four-request diagnostic ceiling has been reached")
        self.count+=1
        async with httpx.AsyncHTTPTransport(retries=0) as transport:
            response=await transport.handle_async_request(request)
            await response.aread()
            return response


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',required=True)
    parser.add_argument('--route',required=True)
    args=parser.parse_args()
    source=Path(os.environ['LOCALAPPDATA'])/'dev.mavo.desktop'
    with sqlite3.connect('file:'+(source/'mavo.db').as_posix()+'?mode=ro',uri=True) as db:
        row=db.execute('select id,name,provider,model,credential_id from model_routes where name=? and provider=?',(args.route,'airouter')).fetchone()
    if not row: raise RuntimeError('The named saved AIRouter route was not found')
    route_id,name,provider,model,credential_id=row
    credential=DpapiCredentialStore(source).get(credential_id or provider)
    if not credential: raise RuntimeError('The saved route has no accessible credential')
    credentials=MemoryCredentialStore();credentials.set(credential_id or provider,credential)
    del credential
    transport=BoundedAIRouter()
    root=Path(__file__).resolve().parents[1]
    with TemporaryDirectory(prefix='agent-chat-check-',dir=root/'.build') as temp:
        folder=Path(temp)
        settings=Settings(require_login=False,data_dir=folder,automation_dir=folder/'automation',
            workers_enabled=False,first_run_in_background=False,core_gateway_url=None,dev_manage_core=False,
            max_model_output_tokens=1800,max_concurrent_model_calls=1)
        with TestClient(create_app(settings,credentials=credentials,cloud_transport=transport)) as client:
            client.headers['Authorization']='Bearer '+settings.api_token
            runtime=client.app.state.crew_runtime
            with runtime.factory() as session:
                session.add(ModelRoute(id=route_id,name=name,provider=provider,model=model,credential_id=credential_id))
                session.commit()
            origin=client.post('/api/v1/core/conversations').json()
            original='On demand, offer one friendly sentence encouraging a small useful step at work. No tools, account reads or notifications.'
            proposal=CoordinatorDecision.model_validate({'reply':'Seeded read-only setup fixture.','crew_proposal':{
                'name':'Conversation Sandbox','template_id':'project','responsibilities':original,
                'route_id':route_id,'trigger_type':'manual','composition':{'agents':[
                    {'key':'writer','name':'Focus Writer','role':'Write the requested work tip','instructions':original,'capabilities':['model:invoke'],'completion_criteria':'The requested text only.'},
                    {'key':'editor','name':'Clarity Editor','role':'Check the final wording','instructions':'Review the preceding text and return a concise final answer that obeys the Crew instructions. No tools or external actions.','capabilities':['model:invoke'],'depends_on':['writer'],'completion_criteria':'Correct requested wording and format, no commentary.'}]}}})
            with runtime.factory() as session:
                crew=runtime.planner.apply_plan(session,proposal,None)
                thread=session.get(CoordinatorSession,origin['session_id']);thread.crew_id=crew.id;thread.crew_ids=[crew.id]
                session.commit();identifier=crew.id
            activated=client.post(f'/api/v1/crew/{identifier}/access',json={'route_id':route_id,'skip_test':True})
            activated.raise_for_status()
            client.delete('/api/v1/conversations/'+origin['id']).raise_for_status()
            with runtime.factory() as session:
                assert session.get(Conversation,origin['id']) is None
            async def forbidden_core(*a,**kw):
                raise AssertionError('This diagnostic must not use Mavo Core after setup')
            runtime.planner.coordinator.complete=forbidden_core
            question='Instead of one sentence, give me exactly two short bullet-point work tips from now on. No heading, no intro and no sign-off. No tools or notifications.'
            reply=client.post(f'/api/v1/crew/{identifier}/asks',json={'question':question})
            reply.raise_for_status();item=reply.json()
            assert item.get('kind')=='update','The model did not prepare an in-room update: '+str(item.get('kind'))
            update_id=item['update_id']
            review=client.get(f'/api/v1/crew/{identifier}/updates/{update_id}').json()
            assert not review['actions'] and not review['required'],'Unexpected access requested'
            saved=client.post(f'/api/v1/crew/{identifier}/updates/{update_id}',json={'scope':'persistent','grants':[],'actions':[]})
            saved.raise_for_status()
            client.post(f'/api/v1/crew/{identifier}/run-now').raise_for_status()
            client.portal.call(dispatch,runtime,identifier)
            with runtime.factory() as session:
                run_id=session.scalar(select(TaskRun.id).where(TaskRun.crew_id==identifier))
            import time
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                result=client.get('/api/v1/tasks/'+run_id).json()
                if result['status'] not in {'running','queued'}:break
                time.sleep(.2)
            assert result['status']=='done','Worker outcome: '+result['status']
            text=result.get('result') or ''
            bullets=len(re.findall(r'(?m)^\s*[-•]\s+|\\item\b',text))
            assert bullets==2,'The live final report did not contain exactly two bullets'
            print(json.dumps({'status':'passed','provider':provider,'requests':transport.count,
                'origin_chat_deleted':True,'agent_chat_updated_without_core':True,'worker_steps':len(result['steps']),
                'final_bullets':bullets,'external_actions':0,'live_workspace_changed':False}))
            print('Live synthetic report:\n'+text)


if __name__=='__main__':main()
