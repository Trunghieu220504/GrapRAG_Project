import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./tests',timeout:45000,workers:1,use:{baseURL:'http://127.0.0.1:8011',headless:true},
 webServer:{command:'..\\.venv\\Scripts\\python.exe -m uvicorn backend.main:app --app-dir .. --host 127.0.0.1 --port 8011',url:'http://127.0.0.1:8011/api/health',reuseExistingServer:false,env:{GRAPHRAG_DATA:'../test-results/browser-projects'}},
 projects:[{name:'desktop',use:{viewport:{width:1440,height:950}}},{name:'mobile',use:{viewport:{width:390,height:844},isMobile:true,deviceScaleFactor:1}}]});
