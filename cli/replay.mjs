import {pathToFileURL} from 'node:url'
import {readFileSync} from 'node:fs'
const task=await import(pathToFileURL(process.argv[2]))
try { console.log(JSON.stringify(await task.default(JSON.parse(readFileSync(0,'utf8'))))) }
catch(e){console.error(e.message);process.exitCode=1}
