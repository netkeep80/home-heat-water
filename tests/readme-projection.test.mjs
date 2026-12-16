import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {renderReadme, expectedProjectionState,verifyReadme} from "../scripts/render-readme.mjs";
const read=p=>readFileSync(new URL("../"+p,import.meta.url),"utf8");
test("README is a current RepoGuard v6 generated whole-file Projection",()=>{
 assert.equal(verifyReadme(),true);
 assert.equal(renderReadme(),read("README.md"));
 const projected=expectedProjectionState().entries[0];
 assert.equal(projected.model.target.ownership,"generated");
 assert.equal(projected.model.target.path,"README.md");
 assert.equal(projected.build.model_identity.length,64);
});
test("source model contains no copied normative statements",()=>{
 const model=read("model/readme-model.json");
 for(const id of JSON.parse(model).requirement_ids){
  const value=read("requirements/"+id+".rg.yaml");
  const literal=/^normative:\s*("(?:\\.|[^"\\])*")\s*$/m.exec(value)?.[1];
  assert.ok(literal);
  const normative=JSON.parse(literal);
  assert.ok(!model.includes(normative));
  assert.ok(read("README.md").includes(normative));
 }
});
test("generated README pins v6 and advertises the Pages URL",()=>{
 const body=renderReadme();
 assert.match(body,/github\.io\/home-heat-water\//);
 assert.match(body,/e6525dc4033f08e7c8b04f2a4695b529f6a0a2eb/);
 assert.ok(!body.includes("6490ddc499ce01fa35b854dd4afbe0996d444165"));
 assert.ok(!body.includes("b8aaf22b11d8f045bc47b78f0a2a0808ae208b71"));
 assert.match(body,/RepoGuard 6\.3\.0/);
});
test("a simulated README manual edit diverges from deterministic projection",()=>{
 assert.notEqual(renderReadme()+"unauthorized manual edit",read("README.md"));
});

test("ANet bootstrap locates project memory and live authority",()=>{
 const binding=JSON.parse(read(".anet/memory.json"));
 assert.equal(binding.project,"netkeep80/home-heat-water");
 assert.equal(binding.memory,"https://github.com/netkeep80/home-heat-water/issues/56");
 assert.match(binding.protocol,/netkeep80\/anet-memory\/blob\/[0-9a-f]{40}\/ARCHITECTURE\.md$/);
 assert.match(binding.start,/summary\.json/);
 assert.match(binding.start,/SHA-256/);
 assert.match(binding.start,/#38 NEXT/);
 assert.match(renderReadme(),/\.anet\/memory\.json/);
});
