import {mkdir,copyFile,rm} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
const root=fileURLToPath(new URL('.',import.meta.url)),dist=join(root,'dist');
await rm(dist,{recursive:true,force:true});await mkdir(dist,{recursive:true});
for(const file of ['index.html','style.css','app.mjs','corpus.mjs','favicon.svg','_headers'])await copyFile(join(root,file),join(dist,file));
console.log('Built six allowlisted public assets; Worker and configuration excluded.');
