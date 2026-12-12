import {loadMicroPython} from './python.js'
import app from './app.js'

export async function execute(kind, event, call) {
  const lines = []
  const mp = await loadMicroPython({heapsize:4194304, pystack:4096,
    stdout:line=>{ lines.push(line); if(lines.length>15)lines.shift() }})
  for(const [name,source] of Object.entries(app.files)){
    const path='/'+name
    if(name.includes('/'))mp.FS.mkdirTree(path.slice(0,path.lastIndexOf('/')))
    mp.FS.writeFile(path,source)
  }
  mp.globals.set('_settings',JSON.stringify(app.settings))
  mp.globals.set('_event',JSON.stringify([kind,event]))
  mp.globals.set('_entry','/'+app.entry)
  try {
    mp.runPython(`import sys,json
try:
 import _tg
 _tg.configure(json.loads(_settings))
 _work=_tg.start(_entry,json.loads(_event))
except Exception as e:
 sys.print_exception(e)
 raise`)
    let reply=null
    for(let i=0;i<128;i++){
      mp.globals.set('_reply',JSON.stringify(reply))
      mp.runPython(`try:
 _op=_tg.step(_work,json.loads(_reply))
except Exception as e:
 sys.print_exception(e)
 raise`)
      const op=mp.globals.get('_op')
      if(!op)return
      const [method,params]=JSON.parse(op)
      try { reply={value:await call(method,params)} }
      catch(e){ reply={error:e.message||'SDK failure'} }
    }
    throw Error('More than 128 operations in one update')
  }catch(e){
    const trace=lines.lastIndexOf('Traceback (most recent call last):')
    throw Error(trace<0 ? e.message : lines.slice(trace).join('\n'))
  }
}
