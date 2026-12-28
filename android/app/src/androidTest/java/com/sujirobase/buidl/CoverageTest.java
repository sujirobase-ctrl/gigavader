package com.sujirobase.buidl;

import android.app.AlertDialog;
import android.graphics.Bitmap;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import androidx.test.core.app.ActivityScenario;
import androidx.test.core.app.ApplicationProvider;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import com.chaquo.python.Python;
import com.chaquo.python.PyObject;
import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class CoverageTest {
    private View find(View view,String text){
        if(view instanceof TextView && ((TextView)view).getText().toString().contains(text))return view;
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++){
            View result=find(((ViewGroup)view).getChildAt(i),text);if(result!=null)return result;
        }
        return null;
    }
    @Test public void pageEvidenceIsReadableAndRefreshes() throws Exception {
        BuidlApplication app=ApplicationProvider.getApplicationContext();
        assertEquals("Use isolated QA package", "com.sujirobase.buidl.qa",app.getPackageName());
        long end=System.currentTimeMillis()+30000;
        while(app.model.engine==null && System.currentTimeMillis()<end)Thread.sleep(100);
        assertNotNull(app.model.engine);
        PyObject globals=Python.getInstance().getModule("builtins").callAttr("dict");
        globals.callAttr("__setitem__","engine",app.model.engine);
        Python.getInstance().getModule("builtins").callAttr("exec",
            "from types import SimpleNamespace as NS\nfrom src.resolvers import ResolvedMedia\n"+
            "c=engine.coverage\nc.reset('http://example.invalid/threads/qa','Todas as páginas')\n"+
            "for n in (1,2):\n"+
            " p=NS(page_number=n,post_id=str(n),label='post-'+str(n))\n"+
            " u='http://example.invalid/'+str(n)+'.jpg'\n"+
            " c.post(p,[NS(url=u)],[])\n c.resolved(p,u,[ResolvedMedia(u,'arquivo-'+str(n)+'.jpg')])\n"+
            " c.page(n,'http://example.invalid/page-'+str(n),'read')\n"+
            "c.request('http://example.invalid/2.jpg')\nc.status('http://example.invalid/2.jpg','failed','HTTP 404')\n"+
            "c.data['pages']['2']['posts']['2']['other']=['http://example.invalid/other/'+str(i) for i in range(250)]\n"+
            "c.finish_scan('complete')\n",globals);
        android.content.ClipboardManager clipboard=app.getSystemService(android.content.ClipboardManager.class);
        final android.content.ClipData[] previous={null};
        Field field=MainActivity.class.getDeclaredField("coverageDialog");field.setAccessible(true);
        try(ActivityScenario<MainActivity> screen=ActivityScenario.launch(MainActivity.class)){
            screen.onActivity(a -> previous[0]=clipboard.getPrimaryClip());
            screen.onActivity(a -> find(a.getWindow().getDecorView(),"Fila").performClick());
            screen.onActivity(a -> {
                View button=find(a.getWindow().getDecorView(),"Conferir páginas e arquivos");assertNotNull(button);button.performClick();
            });
            final AlertDialog[] dialog={null};
            end=System.currentTimeMillis()+10000;
            while(dialog[0]==null && System.currentTimeMillis()<end){
                Thread.sleep(100);screen.onActivity(a -> {try{AlertDialog d=(AlertDialog)field.get(a);if(d!=null && d.isShowing() && find(d.getWindow().getDecorView(),"Página 1 · trocar")!=null)dialog[0]=d;}catch(Exception e){throw new RuntimeException(e);}});
            }
            assertNotNull(dialog[0]);
            screen.onActivity(a -> {
                try {
                    java.lang.reflect.Method method=MainActivity.class.getDeclaredMethod("showCoverage",int.class,int.class);
                    method.setAccessible(true);method.invoke(a,2,0);
                }catch(Exception e){throw new RuntimeException(e);}
            });
            Thread.sleep(800);
            screen.onActivity(a -> {
                try {
                    AlertDialog d=(AlertDialog)field.get(a);
                    assertTrue(((TextView)find(d.getWindow().getDecorView(),"HTTP 404")).isTextSelectable());
                    assertTrue(((TextView)find(d.getWindow().getDecorView(),"Arquivos com tentativa")).isTextSelectable());
                    find(d.getWindow().getDecorView(),"Copiar página completa").performClick();
                }catch(Exception e){throw new RuntimeException(e);}
            });
            Thread.sleep(800);
            screen.onActivity(a -> {
                assertNotNull(clipboard.getPrimaryClip());
                String copied=clipboard.getPrimaryClip().getItemAt(0).coerceToText(a).toString();
                assertTrue(copied.contains("HTTP 404"));assertTrue(copied.contains("other/249"));
                assertTrue(copied.contains("Thread:"));
            });
            screen.onActivity(a -> {
                try {
                    AlertDialog d=(AlertDialog)field.get(a);assertTrue(d.isShowing());
                    assertNotNull(find(d.getWindow().getDecorView(),"post-2"));
                    assertNotNull(find(d.getWindow().getDecorView(),"HTTP 404"));
                    assertNotNull(find(d.getWindow().getDecorView(),"Solicitações GET: 1"));
                    d.getButton(AlertDialog.BUTTON_NEUTRAL).performClick();
                }catch(Exception e){throw new RuntimeException(e);}
            });
            Thread.sleep(800);
            Bitmap image=InstrumentationRegistry.getInstrumentation().getUiAutomation().takeScreenshot();
            try(FileOutputStream out=new FileOutputStream(new File(app.getFilesDir(),"coverage-ui.png"))){image.compress(Bitmap.CompressFormat.PNG,100,out);}image.recycle();
            screen.onActivity(a -> {
                try {AlertDialog d=(AlertDialog)field.get(a);assertNotNull(find(d.getWindow().getDecorView(),"post-2"));d.getButton(AlertDialog.BUTTON_POSITIVE).performClick();}
                catch(Exception e){throw new RuntimeException(e);}
            });
            Thread.sleep(150);
            screen.onActivity(a -> {try{assertFalse(((AlertDialog)field.get(a)).isShowing());}catch(Exception e){throw new RuntimeException(e);}});
        } finally {
            InstrumentationRegistry.getInstrumentation().runOnMainSync(() -> {
                if(previous[0]!=null)clipboard.setPrimaryClip(previous[0]);else clipboard.clearPrimaryClip();
            });
        }
    }
}
