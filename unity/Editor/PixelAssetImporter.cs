// Importação dos assets do pixel-asset-pipeline na Unity (testado em Unity 6000.7 + URP 17).
//
// Copie a pasta unity/Editor para Assets/ do projeto (ex.: Assets/PixelAssetPipeline/Editor/).
// Vale para tudo que estiver dentro de uma pasta chamada "PixelAssets" (ex.: Assets/PixelAssets/policial/).
// Coloque lá o <nome>.fbx e o <nome>.png de 50_export/.
//
// Texturas: filtro Point, sem compressão, mipmaps ligados (reduzem a cintilação de longe;
//           desligue MIPMAPS abaixo para pixel nítido em qualquer distância), wrap Clamp.
// Modelos:  escala 1, normais do arquivo, sem rig/animação (fora do MVP), material
//           <nome>_mat.mat criado ao lado com o shader SHADER e ligado ao FBX por remap.

using System.IO;
using UnityEditor;
using UnityEngine;

namespace PixelAssetPipeline
{
    public class PixelAssetImporter : AssetPostprocessor
    {
        public const string FOLDER = "PixelAssets";
        public const bool MIPMAPS = true;
        // Unlit mostra a textura exatamente como pintada (a iluminação já está na textura).
        // Troque por "Universal Render Pipeline/Simple Lit" para receber luz da cena.
        public const string SHADER = "Universal Render Pipeline/Unlit";

        static bool InScope(string path) => path.Replace('\\', '/').Contains("/" + FOLDER + "/");

        void OnPreprocessTexture()
        {
            if (!InScope(assetPath)) return;
            var ti = (TextureImporter)assetImporter;
            ti.textureType = TextureImporterType.Default;
            ti.sRGBTexture = true;
            ti.filterMode = FilterMode.Point;
            ti.textureCompression = TextureImporterCompression.Uncompressed;
            ti.mipmapEnabled = MIPMAPS;
            ti.wrapMode = TextureWrapMode.Clamp;
            ti.npotScale = TextureImporterNPOTScale.None;
            ti.alphaSource = TextureImporterAlphaSource.None;
            ti.maxTextureSize = 2048;
        }

        void OnPreprocessModel()
        {
            if (!InScope(assetPath)) return;
            var mi = (ModelImporter)assetImporter;
            mi.globalScale = 1f;
            mi.useFileScale = true;
            mi.bakeAxisConversion = false;
            mi.importNormals = ModelImporterNormals.Import;
            mi.importTangents = ModelImporterTangents.None;
            mi.importBlendShapes = false;
            mi.importCameras = false;
            mi.importLights = false;
            mi.animationType = ModelImporterAnimationType.None;
            mi.importAnimation = false;
            mi.materialImportMode = ModelImporterMaterialImportMode.ImportStandard;
            mi.materialLocation = ModelImporterMaterialLocation.InPrefab;
        }

        static void OnPostprocessAllAssets(string[] imported, string[] deleted, string[] moved, string[] movedFrom)
        {
            foreach (var path in imported)
            {
                if (!InScope(path) || !path.ToLowerInvariant().EndsWith(".fbx")) continue;
                EnsureMaterial(path);
            }
        }

        static void EnsureMaterial(string fbxPath)
        {
            var dir = Path.GetDirectoryName(fbxPath).Replace('\\', '/');
            var name = Path.GetFileNameWithoutExtension(fbxPath);
            var texPath = $"{dir}/{name}.png";
            var matPath = $"{dir}/{name}_mat.mat";
            var tex = AssetDatabase.LoadAssetAtPath<Texture2D>(texPath);
            if (tex == null)
            {
                Debug.LogWarning($"[PixelAssets] {texPath} não encontrado para {fbxPath}");
                return;
            }

            var mat = AssetDatabase.LoadAssetAtPath<Material>(matPath);
            if (mat == null)
            {
                var shader = Shader.Find(SHADER) ?? Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard");
                mat = new Material(shader) { name = name + "_mat" };
                AssetDatabase.CreateAsset(mat, matPath);
            }
            if (mat.HasProperty("_BaseMap")) mat.SetTexture("_BaseMap", tex);
            if (mat.HasProperty("_MainTex")) mat.SetTexture("_MainTex", tex);
            if (mat.HasProperty("_Smoothness")) mat.SetFloat("_Smoothness", 0f);
            EditorUtility.SetDirty(mat);

            // liga todos os materiais embutidos no FBX (qualquer nome) ao material externo
            var mi = (ModelImporter)AssetImporter.GetAtPath(fbxPath);
            var map = mi.GetExternalObjectMap();
            bool changed = false;
            foreach (var embedded in AssetDatabase.LoadAllAssetsAtPath(fbxPath))
            {
                if (!(embedded is Material)) continue;
                var id = new AssetImporter.SourceAssetIdentifier(typeof(Material), embedded.name);
                if (map.TryGetValue(id, out var current) && current == mat) continue;
                mi.AddRemap(id, mat);
                changed = true;
            }
            if (changed) mi.SaveAndReimport();
        }
    }
}
