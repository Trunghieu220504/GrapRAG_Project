import {test,expect} from '@playwright/test';
test('chat, documents, graph, settings and responsive layout',async({page},info)=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/');
 await expect(page.getByRole('heading',{name:'Bạn muốn tìm hiểu điều gì hôm nay?'})).toBeVisible();
 await expect(page.getByRole('textbox',{name:'Câu hỏi'})).toBeVisible();
 await page.screenshot({path:'../test-results/'+info.project.name+'-chat.png',fullPage:true});
 async function nav(name:string){if(info.project.name==='mobile')await page.getByTitle('Mở menu').click();await page.getByRole('navigation').getByRole('button',{name:new RegExp('^'+name)}).click();}
 await nav('Tài liệu');
 await expect(page.getByRole('heading',{name:'Tài liệu',exact:true})).toBeVisible();
 await nav('Đồ thị tri thức');
 await expect(page.getByText('Chưa có thực thể')).toBeVisible();
 await page.screenshot({path:'../test-results/'+info.project.name+'-graph-empty.png',fullPage:true});
 await nav('Cài đặt');await expect(page.getByRole('heading',{name:'Model sinh văn bản'})).toBeVisible();
 await expect(page.getByText('8.192 token')).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
 expect(errors).toEqual([]);
});
