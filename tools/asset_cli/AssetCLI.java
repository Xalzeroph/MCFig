import com.google.gson.*;
import java.util.*;
import nl.bramstout.mcworldexporter.*;
import nl.bramstout.mcworldexporter.commands.*;
import nl.bramstout.mcworldexporter.model.*;
import nl.bramstout.mcworldexporter.nbt.*;
import nl.bramstout.mcworldexporter.world.BlockRegistry;
import nl.bramstout.mcworldexporter.translation.TranslationRegistry;
import nl.bramstout.mcworldexporter.resourcepack.*;
import nl.bramstout.mcworldexporter.entity.*;

public class AssetCLI {
 public static void main(String[] args) {
   CommandRegistry.registerCommand("resolveAssets", Resolve.class);
   MCWorldExporter.main(args);
 }
 public static class Resolve extends Command {
  static String val(JsonObject o,String k,String d){return o.has(k)?o.get(k).getAsString():d;}
  static int num(JsonObject o,String k){return o.has(k)?o.get(k).getAsInt():0;}
  static NbtTagCompound props(JsonObject o,String k){
   return o.has(k)?(NbtTagCompound)NbtTag.fromJsonValue(o.get(k)):NbtTagCompound.newNonPooledInstance(k);
  }
  static JsonObject model(Model m) throws Exception {
   JsonObject j=m.toJson();
   JsonArray faces=j.getAsJsonArray("faces");
   for(int i=0;i<m.getFaces().size();i++){
    ModelFace f=m.getFaces().get(i);
    String texture=m.getTexture(f.getTexture());
    if(texture!=null && texture.startsWith("banner:") && m.getExtraData()!=null && !m.getExtraData().isEmpty()) {
      texture=BannerTextureCreator.createBannerTexture(m.getExtraData(),texture);
    }
    faces.get(i).getAsJsonObject().addProperty("texturePath",texture);
   }
   return j;
  }
  public JsonObject run(JsonObject request){
   BannerTextureCreator.load();
   JsonArray results=new JsonArray();
   for(JsonElement element:request.getAsJsonArray("assets")){
    JsonObject q=element.getAsJsonObject(),r=new JsonObject();r.add("request",q);
    String id=val(q,"id",""),kind=val(q,"kind","");
    try {
     JsonArray models=new JsonArray();
     if(kind.equals("block")){
      NbtTagCompound state=TranslationRegistry.DEFAULT_PROPERTIES_JAVA.addDefaultProperties(id,props(q,"properties"));
      int bid=BlockRegistry.getIdForName(id,state,0,new Reference<>());
      int x=num(q,"x"),y=num(q,"y"),z=num(q,"z");
      BakedBlockState b=BlockStateRegistry.getBakedStateForBlock(bid,x,y,z,0,false);
      List<Model> ms=new ArrayList<>();b.getModels(x,y,z,ms);
      for(Model m:ms)models.add(model(m));
      r.addProperty("air",b.isAir());
      if(b.getTint()!=null)r.add("tint",b.getTint().toJson());
     } else if(kind.equals("item")){
      NbtTagCompound state=props(q,"properties");
      ItemHandler h=ResourcePacks.getItemHandler(id,state);
      if(h==null)throw new IllegalArgumentException("No item handler");
      String display=val(q,"display","gui");
      Model m=h.getModel(id,state,display);
      if(m==null)throw new IllegalArgumentException("No model");
      m.applyTransformation(display);models.add(model(m));
     } else if(kind.equals("entity")){
      Entity e=EntityRegistry.getEntity(id,props(q,"data"));
      if(e==null)throw new IllegalArgumentException("No entity handler");
      Model m=e.getModel();if(m==null)throw new IllegalArgumentException("No entity model");
      m.addRootBone();models.add(model(m));
     } else throw new IllegalArgumentException(kind);
     r.add("models",models);r.addProperty("status","success");
    }catch(Exception e){r.addProperty("status","error");r.addProperty("error",e.toString());}
    results.add(r);
   }
   JsonObject out=new JsonObject();out.add("assets",results);return out;
  }
 }
}
