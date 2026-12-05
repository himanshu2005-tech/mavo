"""Create one stopped, tool-free sample through the running Mavo API. No AI calls."""
import argparse
from pathlib import Path

import httpx
import psutil


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--create',action='store_true',required=True)
    parser.add_argument('--route',required=True)
    args=parser.parse_args()
    target=(Path(__file__).resolve().parents[1]/'backend/.venv/Scripts/python.exe').resolve()
    candidates=[]
    for process in psutil.process_iter(['cmdline']):
        command=process.info['cmdline'] or []
        if not command or Path(command[0]).resolve()!=target or 'mavo.main' not in command or '--port' not in command:
            continue
        try:
            token=process.environ().get('MAVO_API_TOKEN')
            if token:candidates.append((int(command[command.index('--port')+1]),token))
        except (psutil.AccessDenied,psutil.NoSuchProcess,ValueError):continue
    if len({p for p,_ in candidates})!=1:raise RuntimeError('Exactly one running Mavo from this checkout is required')
    port,token=candidates[0]
    with httpx.Client(base_url=f'http://127.0.0.1:{port}/api/v1',headers={'Authorization':'Bearer '+token},trust_env=False,timeout=30) as client:
        routes=client.get('/routes');routes.raise_for_status()
        route=next((r for r in routes.json() if r['name']==args.route),None)
        if not route:raise RuntimeError('The named saved route was not found')
        name='Conversation Sandbox (Sample)'
        existing=client.get('/crew');existing.raise_for_status()
        if any(c['name']==name for c in existing.json()):raise RuntimeError('The sample already exists; it was not overwritten')
        instructions='When asked, return exactly two short bullet-point work-focus tips. No heading, introduction or sign-off. Do not read accounts, browse, run tools or send notifications. The result belongs in this agent chat only.'
        created=client.post('/crew',json={'name':name,'template_id':'project','responsibilities':instructions,
            'trigger_type':'manual','route_id':route['id'],'autonomy_mode':'reactive','allow_notifications':False,
            'max_model_calls':5,'daily_call_limit':12})
        created.raise_for_status();identifier=created.json()['id']
        members=[{'key':'writer','name':'Focus Writer','role':'Write the requested focus tips',
            'instructions':instructions,'capabilities':['model:invoke'],'actions':[],'depends_on':[],
            'completion_criteria':'Exactly the requested two bullets; no extra commentary.'},
            {'key':'editor','name':'Clarity Editor','role':'Check and deliver the final wording',
             'instructions':'Review the preceding text against the current Crew goal and deliver only the corrected final response. No tools, notifications or external actions.',
             'capabilities':['model:invoke'],'actions':[],'depends_on':['writer'],'completion_criteria':'Correct requested format and useful wording, no commentary.'}]
        proposal=client.post('/configuration/proposals',json={'crew_id':identifier,'scope':'persistent','reason':'Stopped read-only sample for in-room conversation refinement.','changes':{'composition':{'agents':members}}})
        proposal.raise_for_status()
        applied=client.post('/configuration/'+proposal.json()['id']+'/apply');applied.raise_for_status()
        assert applied.json()['status']=='applied'
        found=next(c for c in client.get('/crew').json() if c['id']==identifier)
        assert not found['is_running'] and set(found['permissions'])=={'model:invoke'}
        assert len([a for a in found['agents'] if a['status']=='active'])==2
        print(f"Created {name}: stopped, manual only, two specialists, no tools/accounts/notifications. No model calls.")


if __name__=='__main__':main()
