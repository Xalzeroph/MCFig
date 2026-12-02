const fs = require('fs');
const path = require('path');
const ELK = require(path.join(process.argv[2], 'node_modules', 'elkjs', 'lib', 'elk.bundled.js'));
new ELK().layout(JSON.parse(fs.readFileSync(0,'utf8'))).then(result => {
  process.stdout.write(JSON.stringify(result));
}).catch(error => {console.error(error);process.exitCode=1;});
