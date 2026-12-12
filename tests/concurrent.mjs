// A sequential implementation cannot pass: request 1 is held until 2 starts.
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
const {execute}=await import(pathToFileURL(process.argv[2]))
let release
const gate = new Promise(resolve=>{ release=resolve })
let unblocked=false
const log=[]
const http=async (method,p)=>{
  if(method==='sendMessage'){
    log.push(p.text)
    return {text:p.text}
  }
  assert.equal(method,'$http')
  if(p.method_name==='GET'){
    await gate
    unblocked=true
    throw Error('offline')
  }
  assert.equal(unblocked,false)
  release()
  return {status:200,text:'ok',headers:{},url:p.url}
}
await execute('message',{text:'check',chat:{id:123},from:{id:123}},http)
assert.deepEqual(log,['offline/ok'])
