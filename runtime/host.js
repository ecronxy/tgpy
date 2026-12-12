import {api,kv} from 'sdk'
import {execute} from './engine.js'

async function call(method,p){
  switch(method){
    case '$get':return kv.get(p.key,{consistent:true})
    case '$set':return kv.set(p.key,p.value)
    case '$delete':return kv.delete(p.key)
    case 'sendMessage':case 'sendPhoto':case 'editMessageText':
    case 'deleteMessage':case 'answerCallbackQuery':case 'getMe':
      return api[method](p)
    default:throw Error('Unsupported SDK operation '+method)
  }
}

export async function handle(kind,event){
  await execute(kind,event,call)
}
