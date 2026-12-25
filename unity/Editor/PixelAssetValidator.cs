// Validação em batchmode: confere como a Unity importou os assets de Assets/PixelAssets/.
//
// Unity.exe -batchmode -quit -projectPath <projeto> -executeMethod PixelAssetPipeline.PixelAssetValidator.Run -logFile -
// Escreve um JSON por asset em <projeto>/PixelAssetsReport.json e linhas "[PixelAssets]" no log.

using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace PixelAssetPipeline
{
    public static class PixelAssetValidator
    {
        [System.Serializable]
        class Entry
        {
            public string fbx;
            public int triangles;
            public int vertices;
            public bool hasUV;
            public Vector3 boundsSize;
            public Vector3 boundsCenter;
            public Vector3 rotationEuler;
            public Vector3 localScale;
            public string material;
            public string shader;
            public string texture;
            public string filterMode;
            public bool mipmaps;
            public string compression;
            public int textureWidth;
        }

        [System.Serializable]
        class Report { public List<Entry> assets = new List<Entry>(); }

        public static void Run()
        {
            AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
            // reimporta tudo da pasta para reproduzir uma importação nova (texturas antes dos modelos)
            foreach (var filter in new[] { "t:Texture2D", "t:Model" })
                foreach (var g in AssetDatabase.FindAssets(filter, new[] { "Assets" }))
                {
                    var p = AssetDatabase.GUIDToAssetPath(g);
                    if (p.Contains("/" + PixelAssetImporter.FOLDER + "/"))
                        AssetDatabase.ImportAsset(p, ImportAssetOptions.ForceUpdate | ImportAssetOptions.ForceSynchronousImport);
                }
            var report = new Report();
            foreach (var guid in AssetDatabase.FindAssets("t:Model", new[] { "Assets" }))
            {
                var path = AssetDatabase.GUIDToAssetPath(guid);
                if (!path.Contains("/" + PixelAssetImporter.FOLDER + "/")) continue;
                var go = AssetDatabase.LoadAssetAtPath<GameObject>(path);
                var mf = go.GetComponentInChildren<MeshFilter>();
                var mr = go.GetComponentInChildren<MeshRenderer>();
                var e = new Entry { fbx = path };
                if (mf != null && mf.sharedMesh != null)
                {
                    var m = mf.sharedMesh;
                    e.triangles = m.triangles.Length / 3;
                    e.vertices = m.vertexCount;
                    e.hasUV = m.uv != null && m.uv.Length == m.vertexCount;
                    e.boundsSize = m.bounds.size;
                    e.boundsCenter = m.bounds.center;
                    e.rotationEuler = mf.transform.localEulerAngles;
                    e.localScale = mf.transform.localScale;
                }
                if (mr != null && mr.sharedMaterial != null)
                {
                    var mat = mr.sharedMaterial;
                    e.material = AssetDatabase.GetAssetPath(mat);
                    e.shader = mat.shader.name;
                    var tex = (mat.HasProperty("_BaseMap") ? mat.GetTexture("_BaseMap") : mat.mainTexture) as Texture2D;
                    if (tex != null)
                    {
                        var tpath = AssetDatabase.GetAssetPath(tex);
                        var ti = (TextureImporter)AssetImporter.GetAtPath(tpath);
                        e.texture = tpath;
                        e.filterMode = tex.filterMode.ToString();
                        e.mipmaps = tex.mipmapCount > 1;
                        e.compression = ti.textureCompression.ToString();
                        e.textureWidth = tex.width;
                    }
                }
                report.assets.Add(e);
                Debug.Log("[PixelAssets] " + JsonUtility.ToJson(e));
            }
            File.WriteAllText(Path.Combine(Directory.GetCurrentDirectory(), "PixelAssetsReport.json"),
                JsonUtility.ToJson(report, true));
        }
    }
}
