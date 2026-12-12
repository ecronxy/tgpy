import {execFileSync} from 'node:child_process'
import {createHash} from 'node:crypto'
import fs from 'node:fs'
import {transformSync} from 'esbuild'
import {fileURLToPath} from 'node:url'

process.chdir(fileURLToPath(new URL('../',import.meta.url)))
const base='node_modules/@micropython/micropython-webassembly-pyscript/micropython'
const hash=createHash('sha256')
for (const path of ['package-lock.json','cli/runtime.mjs',base+'.wasm',base+'.mjs']) hash.update(fs.readFileSync(path))
const key=hash.digest('hex')
const cache='.cache/'+key
fs.mkdirSync(cache,{recursive:true})
const output=cache+'/python.js'
if (!fs.existsSync(output)) {
  const tmp=cache+'/'+process.pid
  const fd=fs.openSync(tmp+'.log','w')
  try {
    execFileSync('node_modules/.bin/wasm2js',[base+'.wasm','-O','--emscripten','-o',tmp+'.js'],{stdio:['ignore',fd,fd]})
  } catch {
    throw Error('Binaryen failed. See '+tmp+'.log')
  } finally {fs.closeSync(fd)}
  // Replace Emscripten's browser/Node loader with the statically built factory.
  const source=fs.readFileSync(base+'.mjs','utf8')
  const glue=source.replace(/var ENVIRONMENT_IS_WEB=.*?var out=console/,
    'var ENVIRONMENT_IS_NODE=false,ENVIRONMENT_IS_WEB=true,ENVIRONMENT_IS_WORKER=false,ENVIRONMENT_IS_SHELL=false,scriptDirectory="";var out=console')
    .replace('let Module={locateFile:', 'let Module={instantiateWasm:(info,done)=>done({exports:instantiate(info)}),locateFile:')
    .replaceAll('import.meta.url','""')
  if(!glue.includes('instantiate(info)')||!glue.includes('ENVIRONMENT_IS_NODE=false')) throw Error('Unrecognized MicroPython loader')
  const js=fs.readFileSync(tmp+'.js','utf8')+'\n'+glue
  const result=transformSync(js,{minify:true,format:'esm',define:{process:'undefined'}})
  fs.writeFileSync(tmp+'.js',result.code)
  fs.renameSync(tmp+'.js',output)
}
console.log(output)
