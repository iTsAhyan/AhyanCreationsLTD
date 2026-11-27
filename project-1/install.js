let deferredPrompt;
const buttons=[...document.querySelectorAll('[data-install]'),document.getElementById('installButton')].filter(Boolean);
const status=document.getElementById('installStatus');
const nativeButton=document.getElementById('installButton');
window.addEventListener('beforeinstallprompt',event=>{
 event.preventDefault();deferredPrompt=event;
 if(status)status.textContent='এই browser-এ সরাসরি install prompt প্রস্তুত।';
});
async function triggerInstall(){
 if(deferredPrompt){
  deferredPrompt.prompt();
  const result=await deferredPrompt.userChoice;
  if(status)status.textContent=result.outcome==='accepted'?'Install শুরু হয়েছে।':'Install বাতিল করা হয়েছে।';
  deferredPrompt=null;return;
 }
 const isIOS=/iphone|ipad|ipod/i.test(navigator.userAgent);
 const isStandalone=window.matchMedia('(display-mode: standalone)').matches||navigator.standalone;
 if(isStandalone){if(status)status.textContent='অ্যাপটি ইতিমধ্যে installed আছে।';return;}
 if(status)status.textContent=isIOS?'Safari-তে Share → Add to Home Screen চাপুন।':'Browser menu থেকে Install app বা Add to Home screen নির্বাচন করুন।';
}
buttons.forEach(button=>button.addEventListener('click',triggerInstall));
window.addEventListener('appinstalled',()=>{if(status)status.textContent='Ahyan Creations install হয়েছে।';});
