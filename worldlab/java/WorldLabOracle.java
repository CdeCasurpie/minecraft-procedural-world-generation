import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Locale;
import java.util.stream.Collectors;
import com.mojang.serialization.Lifecycle;
import net.minecraft.core.MappedRegistry;
import net.minecraft.core.RegistrationInfo;
import net.minecraft.core.RegistryAccess;
import net.minecraft.SharedConstants;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.data.registries.VanillaRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.Bootstrap;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.NbtIo;
import net.minecraft.util.SimpleBitStorage;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.MultiNoiseBiomeSourceParameterList;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.XoroshiroRandomSource;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;
import net.minecraft.world.level.levelgen.densityfunction.DensitySampler;
import net.minecraft.world.level.levelgen.densityfunction.DensityVolume;
import net.minecraft.world.level.levelgen.presets.WorldPresets;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.PalettedContainerFactory;
import net.minecraft.world.level.chunk.UpgradeData;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.chunk.storage.RegionFile;
import net.minecraft.world.level.chunk.storage.RegionFileVersion;
import net.minecraft.world.level.chunk.storage.RegionStorageInfo;
import net.minecraft.world.level.chunk.storage.SerializableChunkData;
import net.minecraft.world.level.block.state.BlockState;
import it.unimi.dsi.fastutil.shorts.ShortList;

/** Invoca funciones puras en registros vanilla; nunca abre un mundo ni un servidor. */
public class WorldLabOracle {
    public static void main(String[] args) throws Exception {
        Locale.setDefault(Locale.ROOT);
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        if (args[0].equals("climate")) {
            var preset = MultiNoiseBiomeSourceParameterList.Preset.OVERWORLD;
            for (var entry : MultiNoiseBiomeSourceParameterList.knownPresets().get(preset).values()) {
                var p = entry.getFirst();
                var intervals = new Climate.Parameter[] {
                    p.temperature(), p.humidity(), p.continentalness(), p.erosion(), p.depth(), p.weirdness()
                };
                var row = new StringBuilder("WL\t").append(entry.getSecond().identifier());
                for (var span : intervals) row.append('\t').append(span.min()).append('\t').append(span.max());
                Bootstrap.realStdoutPrintln(row.append('\t').append(p.offset()).toString());
            }
            return;
        }
        long seed = Long.parseLong(args[1]);
        var lookup = VanillaRegistries.createWorldLookup();
        var generator = (NoiseBasedChunkGenerator) WorldPresets.getNormalOverworld(lookup).generator();
        var settings = generator.generatorSettings().value();
        var router = settings.noiseRouter();
        var dims = settings.noiseSettings();
        var height = LevelHeightAccessor.create(dims.minY(), dims.height());
        var world = RandomState.create(lookup.lookupOrThrow(Registries.NOISE), seed, settings);
        var climate = world.createClimateSampler(SamplerContext.EMPTY_UNCACHED);
        var rawDensity = new DensitySampler.Bound(world.getSampler(router.finalDensity()), SamplerContext.EMPTY_UNCACHED);
        var biomeSource = (MultiNoiseBiomeSource) generator.getBiomeSource();
        var noise = world.getOrCreateNoise(ResourceKey.create(Registries.NOISE,
            Identifier.withDefaultNamespace("continentalness")));
        if (args[0].equals("sample")) {
            var mapped = new MappedRegistry<Biome>(Registries.BIOME, Lifecycle.stable());
            lookup.lookupOrThrow(Registries.BIOME).listElements().forEach(e ->
                mapped.register(e.key(), e.value(), RegistrationInfo.BUILT_IN));
            mapped.freeze();
            var factory = PalettedContainerFactory.create(new RegistryAccess.ImmutableRegistryAccess(List.of(mapped)));
            var dir = Path.of(args[2]).resolve("dimensions/minecraft/overworld/region");
            Files.createDirectories(dir);
            int cx = Integer.parseInt(args[3]), cz = Integer.parseInt(args[4]), n = Integer.parseInt(args[5]);
            for (int dz = 0; dz < n; dz++) for (int dx = 0; dx < n; dx++) {
                emitSample(dir, generator, world, height, climate, biomeSource, mapped, factory,
                           new ChunkPos(cx+dx, cz+dz));
            }
            Bootstrap.realStdoutPrintln("WL\tsample\t" + n*n);
            return;
        }
        if (!args[0].equals("probe")) throw new IllegalArgumentException("unknown command");
        var rng = new XoroshiroRandomSource(seed);
        Bootstrap.realStdoutPrintln("WL\trng\t" + rng.nextLong() + "\t" + rng.nextLong() + "\t" + rng.nextLong());
        try (var input = new BufferedReader(new InputStreamReader(System.in))) {
            for (String line; (line = input.readLine()) != null;) {
                var xyz = line.split(" ");
                int x = Integer.parseInt(xyz[0]), y = Integer.parseInt(xyz[1]), z = Integer.parseInt(xyz[2]);
                var target = climate.sample(Math.floorDiv(x, 4), Math.floorDiv(y, 4), Math.floorDiv(z, 4));
                var biome = biomeSource.getNoiseBiome(target).unwrapKey().orElseThrow().identifier();
                var col = generator.getBaseColumn(x, z, height, world);
                var b = col.getBlock(y);
                int observedTop = dims.minY(), densityTop = dims.minY();
                var volume = new DensityVolume(1, dims.height(), 1, x, dims.minY(), z);
                try (var data = rawDensity.sampleVolume(volume)) {
                    for (int i = 0; i < dims.height(); i++) {
                        int yy = dims.minY() + i;
                        if (data.get(volume.indexUnchecked(0, i, 0)) > 0) densityTop = yy + 1;
                        var block = col.getBlock(yy);
                        if (!block.isAir() && block.getFluidState().isEmpty()) observedTop = yy + 1;
                    }
                }
                var density = world.sampleBlockValueUncached(router.finalDensity(), x, y, z);
                Bootstrap.realStdoutPrintln(String.join("\t", "WL", "point", xyz[0], xyz[1], xyz[2],
                    Float.toString(noise.get(x, y, z)), Float.toString(density),
                    "" + target.temperature(), "" + target.humidity(), "" + target.continentalness(),
                    "" + target.erosion(), "" + target.depth(), "" + target.weirdness(),
                    biome.toString(), "" + densityTop, "" + observedTop,
                    BuiltInRegistries.BLOCK.getKey(b.getBlock()).toString()));
            }
        }
    }

    /** Official column sampling plus the vanilla chunk serializer; no full-stage generation. */
    private static void emitSample(Path dir, NoiseBasedChunkGenerator gen, RandomState world,
        LevelHeightAccessor h, Climate.Sampler climate, MultiNoiseBiomeSource biomes,
        MappedRegistry<Biome> registry, PalettedContainerFactory factory, ChunkPos pos) throws Exception {
        var sections = new ArrayList<SerializableChunkData.SectionData>();
        for (int i = 0; i < h.getSectionsCount(); i++) {
            int sy = h.getMinSectionY() + i;
            var section = new LevelChunkSection(factory);
            section.fillBiomesFromNoise((x, y, z) -> {
                var key = biomes.getNoiseBiome(climate.sample(x, y, z)).unwrapKey().orElseThrow();
                return registry.get(key).orElseThrow();
            }, pos.getMinBlockX()/4, sy*4, pos.getMinBlockZ()/4);
            sections.add(new SerializableChunkData.SectionData(sy, section, null, null));
        }
        var heights = new EnumMap<Heightmap.Types, long[]>(Heightmap.Types.class);
        var ocean = new SimpleBitStorage(9, 256);
        var surface = new SimpleBitStorage(9, 256);
        for (int z = 0; z < 16; z++) for (int x = 0; x < 16; x++) {
            var column = gen.getBaseColumn(pos.getBlockX(x), pos.getBlockZ(z), h, world);
            int top = 0, solid = 0;
            for (int y = h.getMinY(); y <= h.getMaxY(); y++) {
                var block = column.getBlock(y);
                if (!block.isAir()) {
                    LevelChunkSection sec = sections.get(h.getSectionIndex(y)).chunkSection();
                    sec.setBlockState(x, Math.floorMod(y, 16), z, block, false);
                    top = y - h.getMinY() + 1;
                    if (block.getFluidState().isEmpty()) solid = top;
                }
            }
            ocean.set(z*16+x, solid);
            surface.set(z*16+x, top);
        }
        heights.put(Heightmap.Types.OCEAN_FLOOR, ocean.getRaw());
        heights.put(Heightmap.Types.WORLD_SURFACE, surface.getRaw());
        heights.put(Heightmap.Types.MOTION_BLOCKING, surface.getRaw());
        heights.put(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, surface.getRaw());
        var structure = new CompoundTag();
        structure.put("starts", new CompoundTag());
        structure.put("References", new CompoundTag());
        var data = new SerializableChunkData(factory, pos, h.getMinSectionY(), 0, 0, ChunkStatus.FULL,
            null, null, UpgradeData.EMPTY, heights, new ChunkAccess.PackedTicks(List.of(), List.of()),
            new ShortList[h.getSectionsCount()], false, sections, List.of(), List.of(), structure);
        var path = dir.resolve("r." + pos.getRegionX() + "." + pos.getRegionZ() + ".mca");
        try (var region = new RegionFile(new RegionStorageInfo("worldlab_sample", Level.OVERWORLD, "chunk"),
                 path, dir, RegionFileVersion.VERSION_DEFLATE, true)) {
            try (var output = region.getChunkDataOutputStream(pos)) {
                NbtIo.write(data.write(), output);
            }
            try (var input = region.getChunkDataInputStream(pos)) {
                var reopened = SerializableChunkData.parse(h, factory, NbtIo.read(input));
                if (reopened == null || !reopened.chunkPos().equals(pos)) {
                    throw new IllegalStateException("Chunk serialization did not round-trip: " + pos);
                }
                var digest = MessageDigest.getInstance("SHA-256");
                for (var type : List.of(Heightmap.Types.WORLD_SURFACE, Heightmap.Types.OCEAN_FLOOR,
                    Heightmap.Types.MOTION_BLOCKING, Heightmap.Types.MOTION_BLOCKING_NO_LEAVES)) {
                    var values = new SimpleBitStorage(9, 256, reopened.heightmaps().get(type));
                    for (int i = 0; i < 256; i++) hashLine(digest, "" + (values.get(i) + h.getMinY()));
                }
                var states = new java.util.IdentityHashMap<BlockState, String>();
                for (var sec : reopened.sectionData()) {
                    for (int y = 0; y < 16; y++) for (int z = 0; z < 16; z++) for (int x = 0; x < 16; x++) {
                        hashLine(digest, states.computeIfAbsent(sec.chunkSection().getBlockState(x, y, z),
                                                                WorldLabOracle::stateName));
                    }
                    for (int y = 0; y < 4; y++) for (int z = 0; z < 4; z++) for (int x = 0; x < 4; x++) {
                        hashLine(digest, sec.chunkSection().getNoiseBiome(x, y, z).unwrapKey().orElseThrow()
                            .identifier().toString());
                    }
                }
                Bootstrap.realStdoutPrintln("WL\tchunk\t" + pos.x() + "\t" + pos.z() + "\t" +
                    HexFormat.of().formatHex(digest.digest()));
            }
        }
    }

    private static void hashLine(MessageDigest digest, String s) {
        digest.update(s.getBytes(StandardCharsets.UTF_8));
        digest.update((byte) 10);
    }

    private static String stateName(BlockState state) {
        String id = BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString();
        if (state == state.getBlock().defaultBlockState()) return id;
        return id + state.getValues().map(v -> v.property().getName() + "=" + v.valueName()).sorted()
            .collect(Collectors.joining(",", "[", "]"));
    }
}
