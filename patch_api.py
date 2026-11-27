import io
p = r'C:\skyweb projects\personal\agents\apps\dashboard\src\lib\api.ts'
s = io.open(p, encoding='utf-8').read()
add = '''
  approvals: (p:string)=>api.get<{items:CampaignApproval[];total:number}>(`${base(p)}/approvals`),
  autonomy: (p:string)=>api.get<{level:number;levels:Record<string,number>}>(`${base(p)}/autonomy`),
  setAutonomy: (p:string,level:string)=>api.post<{autonomy_level:string}>(`${base(p)}/autonomy`,{level}),
  budget: (p:string)=>api.get<{budget:Record<string,unknown>;paid_execution_enabled:boolean;frequency_caps:Record<string,unknown>}>(`${base(p)}/budget`),
  setBudget: (p:string,d:Record<string,unknown>)=>api.post(`${base(p)}/budget`,d),
  setFreqCaps: (p:string,d:Record<string,unknown>)=>api.post(`${base(p)}/frequency-caps`,d),
  segmentPreview: (p:string,d:Record<string,unknown>)=>api.post<{eligible:number;excluded:number}>(`${base(p)}/segments/preview`,d),
  plan: (p:string)=>api.get<{recommendations:{type:string;objective:string;audience_size:number;evidence:string;missing:string[];previously_run:boolean}[];learnings:{title:string;insight:string}[];funnel:Record<string,number>}>(`${base(p)}/plan`),
  exportCsvUrl: (p:string,id:string)=>`${base(p)}/campaigns/${id}/export.csv`,
  genContent: (p:string,id:string,d:{draft_type:string;use_llm?:boolean})=>api.post<{subject:string;body:string;source:string}>(`${base(p)}/campaigns/${id}/content`,d),
'''
marker = '  experiments: (p:string)=>api.get<{items:unknown[];total:number}>(`${base(p)}/experiments`),\n};'
assert marker in s, 'marker missing'
s = s.replace(marker, '  experiments: (p:string)=>api.get<{items:unknown[];total:number}>(`${base(p)}/experiments`),\n' + add + '};')
io.open(p, 'w', encoding='utf-8').write(s)
print('api.ts patched')
