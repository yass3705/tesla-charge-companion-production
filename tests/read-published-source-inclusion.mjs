import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';

const pages = 'https://yass3705.github.io/tesla-charge-companion-production/';
const repository = 'https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
async function read(base, path) {
  const response = await fetch(new URL(path, base), {cache:'no-store',signal:AbortSignal.timeout(30000)});
  assert.equal(response.status, 200, path);
  const bytes = Buffer.from(await response.arrayBuffer());
  return {bytes,json: () => JSON.parse(bytes)};
}

const paths = {
  shell:'v9-production-shell/shell-config.json',
  registry:'runtime/data/v9/source-registry.json',
  journal:'snapshot-inputs/source-renewals.json',
};
const [shell, embeddedManifest, pointer] = await Promise.all([
  read(pages, paths.shell).then(x=>x.json()),
  read(pages, 'manifest.json').then(x=>x.json()),
  read(repository, 'v9-public-data/current.json').then(x=>x.json()),
]);
assert.ok(shell.snapshotId.endsWith('-r'+process.env.TCC_EXPECTED_PUBLISH_RUN), shell.snapshotId);
assert.equal(shell.snapshotId, embeddedManifest.snapshotId);
assert.match(pointer.revision,/^[a-f0-9]{40}$/);
const remote = repository+pointer.revision+'/';
const remoteManifestResponse = await read(remote, 'data-manifest.json');
assert.equal(sha(remoteManifestResponse.bytes), pointer.manifestSha256);
const remoteManifest = remoteManifestResponse.json();
const available = Object.fromEntries(embeddedManifest.files.map(file=>[file.path,file.sha256]));

async function checkSources(base, files) {
  const readVerified = async path => {
    const payload = await read(base,path);
    assert.equal(sha(payload.bytes),files[path],path);
    return payload.json();
  };
  const [registry, journal] = await Promise.all([readVerified(paths.registry),readVerified(paths.journal)]);
  const renewal = new Map(journal.sources.map(row=>[row.id,row]));
  assert.equal(new Set(registry.sources.map(row=>row.id)).size,registry.sources.length);
  const names = ['path','manifest','tileManifest','auditPath','ionityPath','correctionPath'];
  const normalize = value => new URL(value,'https://audit.test/runtime/').pathname.slice(1);
  return Promise.all(registry.sources.map(async source=>{
    const route = [ ...names.map(k=>source[k]), ...Object.values(source.paths||{}), source.irveIdentityReview?.path ]
      .filter(x=>typeof x==='string').filter((x,i,all)=>all.indexOf(x)===i);
    const filesChecked = route.map(normalize)
      .map(path=>({path,inManifest:Object.hasOwn(files,path)}));
    let indexedFiles = 0;
    const indexIssues=[];
    const indexPath=source.manifest||source.tileManifest;
    if(source.active!==false&&indexPath){
      const index=await readVerified(normalize(indexPath));
      const indexed=(index.tiles||[]).map(tile=>[normalize((source.root||source.tileRoot)+tile.file),tile.sha256]);
      indexed.push(...(index.pages||[]).map(page=>[normalize(source.pageRoot+page.canonicalPath.split('/').at(-1)),page.sha256]));
      indexedFiles=indexed.length;
      for(const [path,digest] of indexed){
        if(!Object.hasOwn(files,path))indexIssues.push({path,issue:'missing'});
        else if(digest&&files[path]!==digest)indexIssues.push({path,issue:'sha256_mismatch'});
      }
    }
    const {served,selection,disposition} = renewal.get(source.id)||{};
    return {id:source.id,countries:source.countries,active:source.active!==false,adapter:source.adapter,
      files:filesChecked,indexedFiles,indexIssues,disposition,disabledReason:source.disabledReason||null,
      run:served?.runId||null,artifact:served?.artifactId||null,date:served?.sourceRetrievedAt||null,
      collection:served?.source||selection?.collection||null};
  }));
}
const [embeddedSources, remoteSources] = await Promise.all([
  checkSources(pages,available),checkSources(remote,remoteManifest.files)
]);
const result = {snapshot:shell.snapshotId,deployedEngine:shell.publicDataEngine,
  remoteSnapshot:remoteManifest.snapshotId,remoteEngine:remoteManifest.engine,
  compatible:shell.publicDataEngine===remoteManifest.engine,pointer:pointer.revision,
  embeddedSources,remoteSources};
console.log(JSON.stringify(result));
